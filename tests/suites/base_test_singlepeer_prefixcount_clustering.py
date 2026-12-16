#
# Copyright (c) 2026 PANTHEON.tech, s.r.o. and others.  All rights reserved.
#
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License v1.0 which accompanies this distribution,
# and is available at http://www.eclipse.org/legal/epl-v10.html
#
# Based on the original Robot Framework integration tests:
# https://github.com/opendaylight/integration-test/blob/901c7e139945b436d95a44b3b592904c3d7a4f9f/csit/suites/bgpcep/bgpclustering/010_singlepeer_prefixcount_1route.robot
# https://github.com/opendaylight/integration-test/blob/901c7e139945b436d95a44b3b592904c3d7a4f9f/csit/suites/bgpcep/bgpclustering/singlepeer_pc_shm_300kroutes.robot
#

from contextlib import contextmanager
import logging

import allure

from libraries import bgp
from libraries import cluster
from libraries import prefix_counting
from controller_testlib import utils
from libraries.variables import variables

TEST_DURATION_MULTIPLIER = variables.TEST_DURATION_MULTIPLIER
ODL_IP = variables.ODL_IP
TOOLS_IP = variables.TOOLS_IP
BGP_TOOL_PORT = variables.BGP_TOOL_PORT
ODL_BGP_PORT = variables.ODL_BGP_PORT
CHECK_PERIOD = 5
REPETITIONS = 4
INITIAL_RESTCONF_RETRIES = 120
INITIAL_RESTCONF_INTERVAL = 1
HOLDTIME = 180
UPDATE = "single"
RIB_INSTANCE = "example-bgp-rib"
BGP_TOOL_LOG_LEVEL = "info"
EXAMPLE_IPV4_TOPOLOGY = "example-ipv4-topology"

log = logging.getLogger(__name__)


class BaseTestSinglePeerPrefixCountClustering:
    """Shared flow of the bgpclustering single peer prefix counting suites.

    The suites of this family only differ in the number of prefixes the single
    iBGP peer advertises, so the whole flow is kept here and the concrete
    suites supply the prefix count via parametrization.
    """

    bgp_speaker_process = None

    @property
    def hosts_to_check(self) -> list[str]:
        """Nodes whose operational datastore every prefix check is run on.

        The Robot originals assert the prefix count on all three members,
        which is the point of a clustering suite: the routes have to be
        visible wherever they are read, not just on the node that owns the
        session. A standalone run gets a single-element list, so the same
        flow serves both topologies unchanged.

        Suites that are expected to see the routes on one node only --
        the non-replicated RIB variants, which read the shard leader --
        override this.

        Args:
            None

        Returns:
            list[str]: Node addresses to verify, in member order.
        """
        return cluster.active_nodes()

    @property
    def rib_host(self) -> str:
        """Node whose RIB is read to confirm the speaker is connected.

        Only the member holding the session has the peer in its RIB, so a
        suite running against an unreplicated RIB has to read that member;
        with a replicated one any node will do, and the default keeps the
        request where every other suite sends it.

        Args:
            None

        Returns:
            str: Node address to verify the session on.
        """
        return ODL_IP

    def run_ingest_cycle(
        self,
        allure_step_with_separate_logging,
        prefixes_count,
        insert,
        withdraw,
        prefill,
    ):
        """Runs one advertise-and-withdraw cycle against an already configured peer.

        Starts the speaker, waits for the topology to fill and verifies the
        count, then kills the speaker and waits for the topology to drain back
        to empty. The peer configuration is deliberately left alone, so the
        cycle can be repeated against a peer configured once by the caller.

        Args:
            allure_step_with_separate_logging: Allure step context manager.
            prefixes_count (int): Number of prefixes the speaker advertises.
            insert (int): Prefixes added per update message.
            withdraw (int): Prefixes withdrawn per update message.
            prefill (int): Prefixes advertised before the measured part starts.

        Returns:
            None
        """
        bgp_filling_timeout = TEST_DURATION_MULTIPLIER * (
            prefixes_count * 6.0 / 10_000 + 35
        )
        bgp_emptying_timeout = bgp_filling_timeout * 3 / 4

        with allure_step_with_separate_logging("step_start_talking_bgp_speaker"):
            # Start Python speaker to connect to ODL.
            self.bgp_speaker_process = bgp.start_bgp_speaker_with_verify_and_retry(
                speaker_ips=TOOLS_IP,
                verify_host=self.rib_host,
                my_ip=TOOLS_IP,
                my_port=BGP_TOOL_PORT,
                peer_ip=ODL_IP,
                peer_port=ODL_BGP_PORT,
                ammount=prefixes_count,
                insert=insert,
                withdraw=withdraw,
                prefill=prefill,
                update=UPDATE,
                listen=False,
                log_level=BGP_TOOL_LOG_LEVEL,
            )

        with allure_step_with_separate_logging(
            "step_wait_for_stable_talking_ip_topology"
        ):
            # Wait until example-ipv4-topology becomes stable. This is done by
            # checking stability of prefix count.
            for host in self.hosts_to_check:
                prefix_counting.wait_for_ipv4_topology_prefixes_to_become_stable(
                    excluded_value=0,
                    timeout=bgp_filling_timeout,
                    wait_period=CHECK_PERIOD,
                    consecutive_times_stable_value=REPETITIONS,
                    topology=EXAMPLE_IPV4_TOPOLOGY,
                    host=host,
                )

        with allure_step_with_separate_logging("step_check_talking_ip_topology_count"):
            # Count the routes in example-ipv4-topology and fail if the count is
            # not correct.
            for host in self.hosts_to_check:
                prefix_counting.check_ipv4_topology_prefixes_count(
                    prefixes_count, topology=EXAMPLE_IPV4_TOPOLOGY, host=host
                )

        with allure_step_with_separate_logging("step_kill_talking_bgp_speaker"):
            # Abort the Python speaker.
            bgp.stop_bgp_speaker(self.bgp_speaker_process)

        with allure_step_with_separate_logging(
            "step_wait_for_stable_ip_topology_after_listening"
        ):
            # Wait until example-ipv4-topology becomes stable again.
            for host in self.hosts_to_check:
                prefix_counting.wait_for_ipv4_topology_prefixes_to_become_stable(
                    excluded_value=prefixes_count,
                    timeout=bgp_emptying_timeout,
                    wait_period=CHECK_PERIOD,
                    consecutive_times_stable_value=REPETITIONS,
                    topology=EXAMPLE_IPV4_TOPOLOGY,
                    host=host,
                )

        with allure_step_with_separate_logging(
            "step_check_for_empty_ip_topology_after_listening"
        ):
            # Example-ipv4-topology should be empty.
            for host in self.hosts_to_check:
                prefix_counting.check_ipv4_topology_is_empty(
                    EXAMPLE_IPV4_TOPOLOGY, host=host
                )

    def run_scenario(
        self,
        allure_step_with_separate_logging,
        prefixes_count,
        insert,
        withdraw,
        prefill,
    ):
        """Runs the advertise-and-withdraw part against the configured peer.

        Runs the cycle once. Subclasses override this to change how often it
        runs; the longevity suite repeats it for a wall clock duration.

        Args:
            allure_step_with_separate_logging: Allure step context manager.
            prefixes_count (int): Number of prefixes the speaker advertises.
            insert (int): Prefixes added per update message.
            withdraw (int): Prefixes withdrawn per update message.
            prefill (int): Prefixes advertised before the measured part starts.

        Returns:
            None
        """
        self.run_ingest_cycle(
            allure_step_with_separate_logging,
            prefixes_count,
            insert,
            withdraw,
            prefill,
        )

    @contextmanager
    def _configured_bgp_peer(self, allure_step_with_separate_logging):
        """Configures the BGP peer for the scenario, and removes it after.

        The removal runs even when the body fails, so a failed run does not
        leave the peer behind for later suites in the same session. A removal
        that fails after the body already failed is logged rather than
        raised, since it would otherwise be reported as the failure and leave
        the real one only in its __context__.

        Args:
            allure_step_with_separate_logging: Allure step context manager.

        Yields:
            None
        """
        body_failed = False
        try:
            with allure_step_with_separate_logging(
                "step_reconfigure_odl_to_accept_connection"
            ):
                # Configure BGP peer module with initiate-connection set to
                # false. The peer stays configured for every cycle the
                # scenario runs.
                bgp.set_bgp_neighbour(
                    ip=TOOLS_IP,
                    holdtime=HOLDTIME,
                    peer_port=BGP_TOOL_PORT,
                    rib_instance=RIB_INSTANCE,
                    passive_mode=True,
                )
            yield
        except BaseException:
            body_failed = True
            raise
        finally:
            with allure_step_with_separate_logging(
                "step_delete_bgp_peer_configuration"
            ):
                try:
                    bgp.delete_bgp_neighbour(ip=TOOLS_IP, rib_instance=RIB_INSTANCE)
                except Exception:
                    if not body_failed:
                        raise
                    log.exception(
                        "Removing the BGP peer configuration failed after the "
                        "scenario had already failed; reporting the scenario "
                        "failure instead."
                    )

    def test_single_peer_prefix_count_clustering(
        self,
        allure_step_with_separate_logging,
        prefixes_count,
        insert,
        withdraw,
        prefill,
    ):
        test_description = getattr(self, "test_description", None)
        if test_description:
            allure.dynamic.description(test_description)

        with allure_step_with_separate_logging(
            "step_check_for_empty_topology_before_talking"
        ):
            # Wait for example-ipv4-topology to come up and empty.
            # Give large timeout for case when BGP boots slower than restconf.
            for host in self.hosts_to_check:
                utils.wait_until_function_pass(
                    INITIAL_RESTCONF_RETRIES,
                    INITIAL_RESTCONF_INTERVAL,
                    prefix_counting.check_ipv4_topology_is_empty,
                    EXAMPLE_IPV4_TOPOLOGY,
                    host=host,
                )

        with self._configured_bgp_peer(allure_step_with_separate_logging):
            self.run_scenario(
                allure_step_with_separate_logging,
                prefixes_count,
                insert,
                withdraw,
                prefill,
            )
