#
# Copyright (c) 2025 PANTHEON.tech, s.r.o. and others.  All rights reserved.
#
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License v1.0 which accompanies this distribution,
# and is available at http://www.eclipse.org/legal/epl-v10.html
#

from collections.abc import Callable, Iterator
import logging
import pytest


from libraries import cluster
from controller_testlib import infra
from libraries.variables import variables

pytest_plugins = ["controller_testlib.fixtures", "netconf_testlib.fixtures"]

KARAF_LOG_LEVEL = variables.KARAF_LOG_LEVEL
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

log = logging.getLogger(__name__)


def pytest_addoption(parser):
    """Adds custom command-line options to pytest."""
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


@pytest.fixture(scope="session")
def get_active_karaf_hosts() -> Callable[[], list[str]]:
    """Provides a function listing the Karaf instances currently under test:
    every cluster member once a cluster is set up, the standalone one
    otherwise."""
    return cluster.active_nodes


@pytest.fixture(scope="session")
def odl_features() -> list[str]:
    """Karaf features the standalone ODL is started with."""
    return ODL_FEATRUES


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
            r"echo 'No running instance of play.py script.'"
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
