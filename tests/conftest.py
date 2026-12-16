#
# Copyright (c) 2025 PANTHEON.tech, s.r.o. and others.  All rights reserved.
#
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License v1.0 which accompanies this distribution,
# and is available at http://www.eclipse.org/legal/epl-v10.html
#

import allure
from collections.abc import Callable
from contextlib import contextmanager
import io
import logging
import os
import pytest
from typing import ContextManager, Generator, Iterator, Callable, List, Optional, Set


from libraries import bgp
from libraries import change_counter
from libraries import cluster
from libraries import infra
from libraries import pcep
from libraries import templated_requests
from libraries.variables import variables

ODL_IP = variables.ODL_IP
TOOLS_IP = variables.TOOLS_IP
RESTCONF_PORT = variables.RESTCONF_PORT
KARAF_LOG_LEVEL = variables.KARAF_LOG_LEVEL
DEFAULT_PCEP_STATS_UPDATE_INTERVAL = variables.DEFAULT_PCEP_STATS_UPDATE_INTERVAL
CLUSTER_MEMBER_IPS = variables.CLUSTER_MEMBER_IPS
ODL_FEATRUES = [
    "odl-integration-compatible-with-all",
    "odl-infrautils-ready, odl-restconf-all",
    "odl-restconf-nb-rfc8040, odl-jolokia",
    "odl-bgpcep-data-change-counter",
    "odl-bgpcep-bgp",
    "odl-bgpcep-bgp-config-example",
    "odl-bgpcep-pcep",
    "odl-bgpcep-bmp",
    "odl-bgpcep-bmp-config-example",
]

# Arguments bgp.delete_bgp_neighbours takes as well, so the peers a suite
# configured are removed from the RIB and the node they were put on.
NEIGHBOUR_DELETE_ARGS = ("rib_instance", "host")
# The same for bgp.delete_bgp_application_peer, which takes no RIB.
APPLICATION_PEER_DELETE_ARGS = ("host",)
# Arguments the peer group members and deletes share with the call
# setting the group up.
PEER_GROUP_SHARED_ARGS = ("rib_instance", "host")

log = logging.getLogger(__name__)


def pytest_addoption(parser):
    """Adds custom command-line options to pytest."""
    parser.addoption(
        "--step-include",
        action="store",
        default=None,
        help="Comma-separated list of step tags to run",
    )
    parser.addoption(
        "--step-exclude",
        action="store",
        default=None,
        help="Comma-separated list of step tags to skip",
    )
    parser.addoption(
        "--longevity",
        action="store_true",
        default=False,
        help="Run longevity soak suites, which are deselected otherwise",
    )


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    """Keeps suites out of a session they do not belong in.

    Longevity suites soak for hours, so --longevity selects them and nothing
    else: without the flag they are deselected, with it everything else is.
    They own their CI job, and running them alongside the ordinary suites
    would mean the standalone rule below silently skipping a longevity suite
    that needs the cluster. A dedicated flag rather than an -m check, because
    -m is matched as text: "not longevity" and "performance or not
    longevity" both contain the marker name while meaning the opposite.

    What is left is kept down to one ODL, whatever shape it has. Every ODL
    fixture here stages its distribution from the same build output into the
    same directories and binds the same ports, and a session fixture is torn
    down only once the session ends. A second one in the same session is
    therefore set up on top of the first rather than after it.

    Two things are kept apart. Standalone and cluster tests cannot share a
    session, and standalone takes priority. Neither can two cluster
    layouts: `pytest -m cluster` collects suites wanting the shard layout
    the distribution ships and suites wanting an unreplicated RIB, and the
    layout of whichever runs first takes priority.

    Keyed on the fixtures rather than the markers, so a suite that requests
    a cluster fixture without marking itself is still caught. Any fixture
    whose name starts with odl_three_node_cluster counts, so a new cluster
    variant is covered the day it is added, and two tests are taken to
    share a cluster when they have one of those fixtures in common: a
    fixture layered on another, such as odl_three_node_cluster_bgp, names
    the one it builds on as well, while a separate layout names none of
    them.

    trylast=True ensures this runs after -m/-k filtering and after the
    ordering plugin, so explicit selections (like `-m cluster`) are not
    overridden and the layout kept is the one that would have run first.

    Args:
        config (pytest.Config): Active pytest configuration.
        items (list[pytest.Item]): Tests collected for this session.

    Returns:
        None
    """
    soak_only = config.getoption("--longevity")
    kept_items, deselected = [], []
    for item in items:
        is_longevity = item.get_closest_marker("longevity") is not None
        target = kept_items if is_longevity == soak_only else deselected
        target.append(item)
    if deselected:
        config.hook.pytest_deselected(items=deselected)
        items[:] = kept_items
        # Say so, otherwise `-m longevity` without the flag looks like a
        # collection bug rather than the protection doing its job.
        reporter = config.pluginmanager.get_plugin("terminalreporter")
        if reporter is not None:
            reporter.write_line(
                f"deselected {len(deselected)} non-longevity test(s); "
                f"--longevity runs the soak suites alone"
                if soak_only
                else f"deselected {len(deselected)} longevity test(s); "
                f"pass --longevity to run them"
            )

    def uses(item: pytest.Item, fixture: str) -> bool:
        return fixture in getattr(item, "fixturenames", ())

    def cluster_fixtures(item: pytest.Item) -> frozenset[str]:
        return frozenset(
            name
            for name in getattr(item, "fixturenames", ())
            if name.startswith("odl_three_node_cluster")
        )

    has_standalone = any(uses(item, "odl_standalone") for item in items)
    has_cluster = any(cluster_fixtures(item) for item in items)

    if has_standalone and has_cluster:
        skip_cluster = pytest.mark.skip(
            reason="Skipped: standalone and cluster tests cannot run in the "
            "same session; standalone takes priority."
        )
        for item in items:
            if cluster_fixtures(item):
                item.add_marker(skip_cluster)
        return

    kept: frozenset[str] = frozenset()
    kept_name = ""
    for item in items:
        used = cluster_fixtures(item)
        if not used:
            continue
        if not kept:
            kept, kept_name = used, min(used)
            continue
        if used & kept:
            kept |= used
            continue
        item.add_marker(
            pytest.mark.skip(
                reason="Skipped: a session can run only one cluster layout; "
                f"the one {kept_name} sets up takes priority."
            )
        )


@pytest.fixture
def allure_step_with_separate_logging(
    request: pytest.FixtureRequest,
) -> Callable[[str], ContextManager[None]]:
    """Provide context manager for Allure steps which separates logging

    This fixture extends standart allure_step context manger with functionality
    to store logs for each step seperately.

    Args:
        request (FixtureRequest): Request fixture for accessing test context.

    Returns:
        Callable: context manager for allure step with seperate logging.
    """

    @contextmanager
    def _log_step(title: str) -> Generator[any, None, None]:
        """Exectue allure step with seperate logging

        Args:
            title (str): Step title.

        Returns:
            Generator[any, None, None]: context manager for allure step
        """
        log_capture_string = io.StringIO()
        handler = logging.StreamHandler(log_capture_string)
        tox_ini_log_fromat = request.config.getini("log_format")
        formatter = logging.Formatter(tox_ini_log_fromat)
        handler.setFormatter(formatter)

        root_logger = logging.getLogger()
        root_logger.addHandler(handler)

        hosts = cluster.active_nodes()
        try:
            with allure.step(title) as allure_step:
                for host in hosts:
                    infra.log_message_to_karaf(f"Starting step: {title}", host=host)
                yield allure_step
        finally:
            for host in hosts:
                infra.log_message_to_karaf(f"End of step: {title}", host=host)
            root_logger.removeHandler(handler)
            log_contents = log_capture_string.getvalue()
            if log_contents:
                allure.attach(
                    log_contents,
                    name=f"Logs for '{title}'",
                    attachment_type=allure.attachment_type.TEXT,
                )

    return _log_step


@pytest.fixture
def step_tag_checker(
    request: pytest.FixtureRequest,
) -> Callable[[Optional[List[str]]], bool]:
    """
    Returns a function that checks if a step should run based on tags.
    Reads --step-include and --step-exclude command-line options.

    Logic mimics Robot Framework:
    1. If --step-include is used, the step *must* match one tag.
    2. If --step-exclude is used, the step *must not* match any tag.
    """
    include_str = request.config.getoption("--step-include")
    exclude_str = request.config.getoption("--step-exclude")

    include_tags = set(include_str.split(",")) if include_str else set()
    exclude_tags = set(exclude_str.split(",")) if exclude_str else set()

    def _should_run_step(tags: Optional[str | List[str]]) -> bool:
        step_tags = {tags} if tags else set()
        if not exclude_tags.isdisjoint(step_tags):
            return False
        if include_tags and include_tags.isdisjoint(step_tags):
            return False
        return True

    return _should_run_step


@pytest.fixture(scope="session", autouse=True)
def initialize_workspace():
    """Session-wide setup to ensure clean workspace directories exist.

    Shared by the standalone and cluster setups, so the directories exist
    regardless of which topology the session runs.

    Args:
        None

    Returns:
        None
    """
    infra.shell("rm -rf tmp && mkdir tmp")
    infra.shell("ls results || mkdir results")


@pytest.fixture(scope="session")
def odl_standalone():
    """Fixture for single instance standalone test session setup.

    It handles setting features to be installed, starting karaf, etc.

    Args:
        None

    Returns:
        None
    """
    try:
        infra.start_odl_with_features(ODL_FEATRUES)
        infra.wait_for_odl_ready(timeout=580)
        infra.execute_karaf_command(f"log:set {KARAF_LOG_LEVEL}")
        yield
    finally:
        infra.stop_all_karaf_instances()


def _run_three_node_cluster(
    modules: dict[str, str] | None = None,
    local_only_shards: tuple[str, ...] = (),
    align_bgp: bool = False,
    align_topology: bool = False,
) -> Iterator[None]:
    """Runs a 3-node cluster for a session, in the given shard layout.

    Stages one Karaf distribution per entry in CLUSTER_MEMBER_IPS, wires them
    into a single pekko cluster and starts every member, then waits for all
    of them to become ready.

    Args:
        modules (dict[str, str] | None): Modules to give a shard of their
            own, as name -> yang namespace.
        local_only_shards (tuple[str, ...]): Shards left unreplicated, each
            member keeping its own. Naming any is checked against the
            running cluster, since a suite reading a single node passes
            either way and would not notice the layout failing to apply.
        align_bgp (bool): Whether to move the BGP listener onto the member
            owning the BGP singleton, which suites driving a speaker need.
        align_topology (bool): Whether to move the ipv4 topology builder
            onto that member too, which suites reading a topology built
            from an unreplicated RIB need.

    Yields:
        None
    """
    try:
        cluster.setup_cluster(modules=modules, local_only_shards=local_only_shards)
        cluster.start_cluster(ODL_FEATRUES)
        cluster.wait_cluster_ready(timeout=580)
        if local_only_shards:
            cluster.verify_shards_are_local_only(local_only_shards)
        cluster.log_shared_port_owners()
        if align_bgp:
            cluster.align_bgp_listener()
        if align_topology:
            cluster.align_topology_builder()
        for member_ip in CLUSTER_MEMBER_IPS:
            infra.execute_karaf_command(f"log:set {KARAF_LOG_LEVEL}", host=member_ip)
        yield
    finally:
        infra.stop_all_karaf_instances()


@pytest.fixture(scope="session")
def odl_three_node_cluster():
    """Fixture for 3-node ODL cluster session setup.

    Every module shares the default shard, which is how the distribution
    ships. Suites needing a module in a shard of its own ask for a fixture
    that says so, such as odl_three_node_cluster_nonreplicated_rib.

    Args:
        None

    Returns:
        None
    """
    yield from _run_three_node_cluster()


@pytest.fixture(scope="session")
def odl_three_node_cluster_bgp(odl_three_node_cluster):
    """Fixture for a 3-node cluster a BGP speaker can actually connect to.

    All three members bind the shared BGP port and one wins at random, but
    peers are registered only by the member owning the BGP singleton, which
    is a separate race. A speaker is therefore refused unless one member
    happens to have won both, so the listener is moved onto the singleton
    owner before any test runs. See libraries/cluster.py for why the port
    cannot simply be given a per-member address.

    Kept apart from odl_three_node_cluster so suites that never touch BGP do
    not pay for a BGP-specific workaround, and so the plain fixture stays
    usable by the PCEP and BMP clustering suites, whose listeners are bound
    inside their singleton and so need no alignment.

    Args:
        None

    Returns:
        None
    """
    cluster.align_bgp_listener()
    yield


@pytest.fixture(scope="session")
def odl_three_node_cluster_nonreplicated_rib():
    """Fixture for a 3-node cluster whose BGP RIB is not replicated.

    Each member keeps its own bgp_rib shard instead of sharing one, which is
    what the nonreplicated_rib Robot suites set up before they run. Routes
    therefore reach only the member holding the session. The topology they
    are exported into is replicated as usual, so every member can still
    serve it; those suites read the topology shard leader because the Robot
    originals do, not because the others have nothing to show.

    bgp_rib and topology are given shards of their own here: a module cannot
    be left unreplicated while it shares the default shard, and the topology
    shard whose leader the suites look up does not otherwise exist.

    The BGP listener is aligned as in odl_three_node_cluster_bgp, since these
    suites drive a speaker too, and the ipv4 topology builder is moved onto
    that same member. The builder is a singleton elected separately from the
    RIB's, so it can land on a member whose own bgp_rib shard stays empty,
    and then no member has a topology to read.

    Args:
        None

    Returns:
        None
    """
    yield from _run_three_node_cluster(
        modules=cluster.NONREPLICATED_RIB_MODULES,
        local_only_shards=("bgp_rib",),
        align_bgp=True,
        align_topology=True,
    )


def _test_context_name(request: pytest.FixtureRequest) -> str:
    """Names the suite a test belongs to, for the karaf markers.

    Tests defined directly in a module have no class, so fall back to the
    module name rather than failing on a missing one.

    Args:
        request (FixtureRequest): Request fixture for accessing test context.

    Returns:
        str: Class name of the test, or its module name if it has no class.
    """
    return request.cls.__name__ if request.cls else request.module.__name__


@pytest.fixture(scope="class", autouse=True)
def log_test_suite_start_end_to_karaf(request: pytest.FixtureRequest):
    """Fixture to log in karaf test suite start and end markers

    Logs to every node in cluster.active_nodes(): all cluster members for a
    cluster session, or just the single standalone node otherwise.

    Args:
        request (FixtureRequest): Request fixture for accessing test context.

    Returns:
        None
    """
    suite_name = _test_context_name(request)
    hosts = cluster.active_nodes()
    for host in hosts:
        infra.log_message_to_karaf(f"Starting suite {suite_name}", host=host)
    yield
    for host in hosts:
        infra.log_message_to_karaf(f"End of suite {suite_name}", host=host)


@pytest.fixture(scope="function", autouse=True)
def log_test_case_start_end_to_karaf(request: pytest.FixtureRequest):
    """Fixture to log in karaf test case start and end markers

    Logs to every node in cluster.active_nodes(): all cluster members for a
    cluster session, or just the single standalone node otherwise.

    Args:
        request (FixtureRequest): Request fixture for accessing test context.

    Returns:
        None
    """
    test_name = f"{_test_context_name(request)}.{request.node.name}"
    hosts = cluster.active_nodes()
    for host in hosts:
        infra.log_message_to_karaf(f"Starting test {test_name}", host=host)
    yield
    for host in hosts:
        infra.log_message_to_karaf(f"End of test {test_name}", host=host)


@pytest.fixture(scope="class")
def teardown_kill_all_running_play_script_processes():
    """Fixture to stop play.py script at the end of test class execution

    Args:
        None

    Returns:
        None
    """
    yield
    infra.shell(
        (
            r"pkill -f '^(.*/)?python3?\s+.*play.py' || "
            r"echo 'No running instance of play.py script.'"
        )
    )

@pytest.fixture(scope="class")
def teardown_kill_all_running_bgp_app_peer_script_processes():
    """Fixture to stop bgp_app_peer.py script at the end of test class execution

    Args:
        None

    Returns:
        None
    """
    yield
    infra.shell(
        (
            r"pkill -f '^(.*/)?python3?\s+.*bgp_app_peer.py' || "
            r"echo 'No running instance of bgp_app_peer.py script.'"
        )
    )

@pytest.fixture(scope="class")
def teardown_kill_all_running_exabgp_processes():
    """Fixture to stop exabgp instaces at the end of test class execution

    Args:
        None

    Returns:
        None
    """
    yield
    infra.shell(
        (
            r"pkill -f '^(.*/)?python3?\s+.*bin/exabgp' || "
            r"echo 'No running instance of exabgp.'"
        )
    )

@pytest.fixture(scope="class")
def teardown_kill_all_running_gobgp_processes():
    """Fixture to stop gobpd instaces at the end of test class execution

    Args:
        None

    Returns:
        None
    """
    yield
    infra.shell(
        (
            "pkill gobgpd || "
            "echo 'No running instance of gobgpd script.'"
        )
    )

@pytest.fixture(scope="class")
def teardown_kill_all_running_pcep_pcc_mock_processes():
    """Fixture to stop pcep-pcc-mock.jar instances at the end of test class execution

    Args:
        None

    Returns:
        None
    """
    yield
    infra.shell(
        (
            r"pkill -f '^(.*/)?java\s+.*pcep-pcc-mock\.jar' || "
            r"echo 'No running instance of pcep-pcc-mock.jar.'"
        )
    )


@pytest.fixture(scope="class")
def teardown_kill_all_running_bmp_mock_processes():
    """Fixture to stop bgp-bmp-mock.jar instances at the end of test class execution

    Args:
        None

    Returns:
        None
    """
    yield
    infra.shell(
        (
            r"pkill -f '^(.*/)?java\s+.*bgp-bmp-mock\.jar' || "
            r"echo 'No running instance of bgp-bmp-mock.jar.'"
        )
    )


@pytest.fixture
def configure_bgp_peers(allure_step_with_separate_logging):
    """Configures BGP peers in ODL and removes them once the test ends.

    Hands the test a function taking what bgp.set_bgp_neighbours takes. The
    peers it configures are removed however the test ends, so a suite that
    fails in the middle still leaves ODL without peers of its own behind.

    The range is recorded before ODL is asked for it, so peers left by a
    request that failed partway through are removed as well. The function
    may be called more than once, for suites configuring peers in several
    rounds; every range is removed, the last one first.

    Args:
        allure_step_with_separate_logging (Callable): Context manager for
            an allure step with separate logging.

    Yields:
        Callable: Function configuring a range of BGP peers.
    """
    configured: list[dict] = []

    def _configure(
        first_neighbour_ip: str,
        count: int,
        *,
        configure_step_title: str = "step_reconfigure_odl_to_accept_connections",
        delete_step_title: str | None = None,
        **kwargs,
    ) -> None:
        """Configures a range of BGP peers, and notes them for removal.

        Args:
            first_neighbour_ip (str): First address of the range.
            count (int): Number of BGP peers to configure.
            configure_step_title (str): Name for the step configuring this
                range, for suites whose ported step name differs.
            delete_step_title (str | None): Name for the step removing this
                range, for suites whose ported step name differs from the
                default. Defaults to the name matching count.
            **kwargs: Passed on to bgp.set_bgp_neighbours.

        Returns:
            None
        """
        configured.append(
            {
                "first_neighbour_ip": first_neighbour_ip,
                "count": count,
                # Suites configuring a single peer name the step in the
                # singular, as the Robot suites they came from did.
                "step": delete_step_title
                or (
                    "step_delete_bgp_peers_configuration"
                    if count > 1
                    else "step_delete_bgp_peer_configuration"
                ),
                "delete_args": {
                    k: v for k, v in kwargs.items() if k in NEIGHBOUR_DELETE_ARGS
                },
            }
        )
        with allure_step_with_separate_logging(configure_step_title):
            bgp.set_bgp_neighbours(first_neighbour_ip, count, **kwargs)

    try:
        yield _configure
    finally:
        failures = []
        for peers in reversed(configured):
            with allure_step_with_separate_logging(peers["step"]):
                try:
                    bgp.delete_bgp_neighbours(
                        peers["first_neighbour_ip"],
                        peers["count"],
                        **peers["delete_args"],
                    )
                except Exception as failure:
                    # Report it, but only once the other ranges are gone.
                    failures.append(failure)
        if failures:
            raise failures[0]


@pytest.fixture
def configure_bgp_application_peer(allure_step_with_separate_logging):
    """Configures a BGP application peer and removes it once the test ends.

    Hands the test a function taking what bgp.set_bgp_application_peer
    takes, and removes the peer however the test ends. As with
    configure_bgp_peers, the peer is recorded before ODL is asked for it.

    Args:
        allure_step_with_separate_logging (Callable): Context manager for
            an allure step with separate logging.

    Yields:
        Callable: Function configuring a BGP application peer.
    """
    configured: list[tuple[str, dict, str]] = []

    def _configure(
        ip: str,
        *,
        configure_step_title: str = (
            "step_reconfigure_odl_to_accept_bgp_application_peer"
        ),
        delete_step_title: str = "step_delete_bgp_application_peer_configuration",
        **kwargs,
    ) -> None:
        """Configures a BGP application peer, and notes it for removal.

        Args:
            ip (str): Address of the BGP application peer.
            configure_step_title (str): Name for the step configuring it.
            delete_step_title (str): Name for the step deleting it.
            **kwargs: Passed on to bgp.set_bgp_application_peer.

        Returns:
            None
        """
        configured.append(
            (
                ip,
                {k: v for k, v in kwargs.items() if k in APPLICATION_PEER_DELETE_ARGS},
                delete_step_title,
            )
        )
        with allure_step_with_separate_logging(configure_step_title):
            bgp.set_bgp_application_peer(ip, **kwargs)

    try:
        yield _configure
    finally:
        for ip, delete_args, delete_step_title in reversed(configured):
            with allure_step_with_separate_logging(delete_step_title):
                bgp.delete_bgp_application_peer(ip, **delete_args)


@pytest.fixture
def raise_karaf_log_levels(allure_step_with_separate_logging):
    """Raises karaf log levels and puts them back once the test ends.

    Hands the test a function taking logger names mapped to the level each
    is to be raised to. Every logger raised goes back to the level the
    session started ODL with, however the test ends, so a suite failing
    while verbose does not leave the suites after it running verbose and
    timing differently because of it.

    Args:
        allure_step_with_separate_logging (Callable): Context manager for
            an allure step with separate logging.

    Yields:
        Callable: Function raising the level of a set of loggers.
    """
    raised: list[tuple[str, str]] = []

    def _raise(levels: dict[str, str], host: str = ODL_IP) -> None:
        """Raises each logger's level, and notes it for restoring.

        Args:
            levels (dict[str, str]): Logger name mapped to its new level.
            host (str): Node whose karaf to set the levels on.

        Returns:
            None
        """
        with allure_step_with_separate_logging("step_change_karaf_logging_levels"):
            for logger_name, level in levels.items():
                # Note before setting, so a logger raised before a later one
                # failed is restored as well.
                raised.append((logger_name, host))
                infra.execute_karaf_command(f"log:set {level} {logger_name}", host=host)

    try:
        yield _raise
    finally:
        if raised:
            failures = []
            with allure_step_with_separate_logging(
                "step_restore_karaf_logging_levels"
            ):
                for logger_name, host in reversed(raised):
                    try:
                        infra.execute_karaf_command(
                            f"log:set {KARAF_LOG_LEVEL} {logger_name}", host=host
                        )
                    except Exception as failure:
                        # One logger left raised must not leave the rest
                        # raised too, so finish before reporting.
                        failures.append(failure)
            if failures:
                raise failures[0]


@pytest.fixture
def configure_bgp_peer_group(allure_step_with_separate_logging):
    """Configures a BGP peer group and removes it once the test ends.

    Hands the test a function setting a peer group up as a template and
    then pointing a range of neighbours at it, which is how the suites
    using groups configure their peers. Both the neighbours and the group
    itself are removed however the test ends, under one step, as the
    suites they were ported from removed them.

    Args:
        allure_step_with_separate_logging (Callable): Context manager for
            an allure step with separate logging.

    Yields:
        Callable: Function configuring a peer group and its members.
    """
    configured: list[dict] = []

    def _configure(
        peer_group_name: str,
        first_neighbour_ip: str,
        count: int,
        *,
        configure_step_title: str = "step_reconfigure_odl_to_accept_connections",
        delete_step_title: str = "step_delete_bgp_peers_configurations",
        **kwargs,
    ) -> None:
        """Configures a peer group and its members, and notes them.

        Args:
            peer_group_name (str): Name of the peer group.
            first_neighbour_ip (str): First address of the member range.
            count (int): Number of members to configure.
            configure_step_title (str): Name for the step configuring them.
            delete_step_title (str): Name for the step removing them.
            **kwargs: Passed on to bgp.set_and_verify_bgp_peer_group.

        Returns:
            None
        """
        shared = {k: v for k, v in kwargs.items() if k in PEER_GROUP_SHARED_ARGS}
        configured.append(
            {
                "peer_group_name": peer_group_name,
                "first_neighbour_ip": first_neighbour_ip,
                "count": count,
                "step": delete_step_title,
                "shared": shared,
            }
        )
        with allure_step_with_separate_logging(configure_step_title):
            bgp.set_and_verify_bgp_peer_group(peer_group_name=peer_group_name, **kwargs)
            bgp.set_bgp_peer_group_members(
                peer_group_name=peer_group_name,
                first_neighbour_ip=first_neighbour_ip,
                count=count,
                **shared,
            )

    try:
        yield _configure
    finally:
        failures = []
        for group in reversed(configured):
            with allure_step_with_separate_logging(group["step"]):
                # Members first, then the group, as the suites removed them.
                try:
                    bgp.delete_bgp_neighbours(
                        group["first_neighbour_ip"],
                        group["count"],
                        **group["shared"],
                    )
                except Exception as failure:
                    failures.append(failure)
                try:
                    bgp.delete_bgp_peer_group(
                        group["peer_group_name"], **group["shared"]
                    )
                except Exception as failure:
                    failures.append(failure)
        if failures:
            raise failures[0]


@pytest.fixture
def configure_data_change_counter(allure_step_with_separate_logging):
    """Points the data change counter at a topology, and puts it back.

    The counter watches one topology at a time, so a suite that points it
    at its own and then fails leaves every suite after it counting
    transactions on a topology they are not driving.

    Args:
        allure_step_with_separate_logging (Callable): Context manager for
            an allure step with separate logging.

    Yields:
        Callable: Function pointing the counter at a topology.
    """
    configured: list[tuple[str, str]] = []

    def _configure(topology_name: str, restore_to: str, host: str = ODL_IP) -> None:
        """Points the counter at a topology, and notes what to restore.

        Args:
            topology_name (str): Topology whose changes to count.
            restore_to (str): Topology to point the counter back at.
            host (str): Node to send the request to.

        Returns:
            None
        """
        configured.append((restore_to, host))
        with allure_step_with_separate_logging("step_reconfigure_data_change_counter"):
            change_counter.set_change_counter(topology_name, host=host)

    try:
        yield _configure
    finally:
        failures = []
        for restore_to, host in reversed(configured):
            with allure_step_with_separate_logging(
                "step_restore_data_change_counter_configuration"
            ):
                try:
                    change_counter.set_change_counter(restore_to, host=host)
                except Exception as failure:
                    failures.append(failure)
        if failures:
            raise failures[0]


@pytest.fixture
def set_pcep_stats_timer(allure_step_with_separate_logging):
    """Sets the PCEP statistics timer, and puts it back once the test ends.

    The timer is one value per node, so a suite that shortens it and then
    fails leaves every suite after it reading statistics refreshed at an
    interval they did not ask for.

    Args:
        allure_step_with_separate_logging (Callable): Context manager for
            an allure step with separate logging.

    Yields:
        Callable: Function setting the timer value.
    """
    hosts: list[str] = []

    def _set(
        timer_value: int, *, step_title: str, host: str = ODL_IP, **kwargs
    ) -> None:
        """Sets the timer value, and notes the node to restore it on.

        Args:
            timer_value (int): Value to set the timer to.
            step_title (str): Name for the step setting it. The suites
                name it after the value they are setting.
            host (str): Node to send the request to.
            **kwargs: Passed on to pcep.set_stat_timer_value.

        Returns:
            None
        """
        # Note before setting, so a value a request failed to apply is
        # restored as well. One entry per node, however many times the
        # test sets it: one restore puts the single value back.
        if host not in hosts:
            hosts.append(host)
        with allure_step_with_separate_logging(step_title):
            pcep.set_stat_timer_value(timer_value, host=host, **kwargs)

    try:
        yield _set
    finally:
        failures = []
        for host in reversed(hosts):
            with allure_step_with_separate_logging(
                "step_set_timer_value_back_to_default"
            ):
                try:
                    pcep.set_stat_timer_value(
                        DEFAULT_PCEP_STATS_UPDATE_INTERVAL, host=host
                    )
                except Exception as failure:
                    # One node left on a short timer must not leave the
                    # rest on one too, so finish before reporting.
                    failures.append(failure)
        if failures:
            raise failures[0]


@pytest.fixture
def configure_from_template(allure_step_with_separate_logging):
    """Configures ODL from a template, and deletes it once the test ends.

    Hands the test a function taking what templated_requests.
    put_templated_request takes, plus a post argument for the suites that
    send POST instead. What it configures is deleted however the test
    ends, so a suite failing in the middle does not leave its
    configuration for the suites after it.

    These suites delete their own configuration in the test body as well,
    sometimes to reconfigure it; those deletes are test steps and stay.
    The delete here therefore accepts the codes ODL answers for data that
    is not there, as well as the ones it answers for data it removed.

    Args:
        allure_step_with_separate_logging (Callable): Context manager for
            an allure step with separate logging.

    Yields:
        Callable: Function configuring ODL from a template.
    """
    configured: dict[str, tuple[str, dict]] = {}

    def _configure(
        template_dir: str, mapping: dict, post: bool = False, **kwargs
    ) -> None:
        """Configures ODL, and notes the URI to delete afterwards.

        Args:
            template_dir (str): Directory holding the template files.
            mapping (dict): Placeholder values for the template.
            post (bool): Send POST instead of PUT. Both send the template
                to the URI the template gives, so the delete is the same.
            **kwargs: Passed on to the request function.

        Returns:
            None
        """
        # Note before configuring, so configuration a request failed to
        # finish applying is deleted as well. Templates differing only in
        # the data they send resolve to one URI; one delete removes it.
        uri = templated_requests.resolve_templated_text(
            f"{template_dir}/location.uri", mapping
        )
        configured.setdefault(uri, (template_dir, dict(mapping)))
        request = (
            templated_requests.post_templated_request
            if post
            else templated_requests.put_templated_request
        )
        request(template_dir, mapping, **kwargs)

    try:
        yield _configure
    finally:
        failures = []
        for template_dir, mapping in reversed(list(configured.values())):
            with allure_step_with_separate_logging(
                "step_delete_remaining_configuration"
            ):
                try:
                    templated_requests.delete_templated_request(
                        template_dir,
                        mapping,
                        expected_code=templated_requests.ALLOWED_DELETE_STATUS_CODES,
                    )
                except Exception as failure:
                    # One piece of configuration left behind must not
                    # leave the rest behind too, so finish before
                    # reporting.
                    failures.append(failure)
        if failures:
            raise failures[0]
