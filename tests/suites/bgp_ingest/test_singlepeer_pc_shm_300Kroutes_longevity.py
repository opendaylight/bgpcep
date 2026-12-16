#
# Copyright (c) 2026 PANTHEON.tech, s.r.o. and others.  All rights reserved.
#
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License v1.0 which accompanies this distribution,
# and is available at http://www.eclipse.org/legal/epl-v10.html
#
# Based on the original Robot Framework integration test:
# https://github.com/opendaylight/integration-test/blob/901c7e139945b436d95a44b3b592904c3d7a4f9f/csit/suites/bgpcep/bgpclustering/singlepeer_pc_shm_300kroutes_longevity.robot
#

import logging
import textwrap

import allure
import pytest

from controller_testlib import infra
from controller_testlib import utils
from libraries.variables import variables
from suites.base_test_singlepeer_prefixcount_clustering import (
    BaseTestSinglePeerPrefixCountClustering,
)
from suites.suite_order import SuiteOrder


PREFIXES_COUNT = 300_000
INSERT = 1
WITHDRAW = 0
PREFILL = 0
LONGEVITY_TEST_DURATION_IN_SECS = variables.LONGEVITY_TEST_DURATION_IN_SECS
# Robot waits a second between scenario repetitions.
SCENARIO_INTERVAL = 1

log = logging.getLogger(__name__)


@pytest.mark.bgp
@pytest.mark.cluster
@pytest.mark.ibgp
@pytest.mark.longevity
@pytest.mark.multi_device
@pytest.mark.performance
@pytest.mark.usefixtures("odl_three_node_cluster_bgp")
@pytest.mark.usefixtures("teardown_kill_all_running_play_script_processes")
@pytest.mark.parametrize(
    "prefixes_count, insert, withdraw, prefill",
    [(PREFIXES_COUNT, INSERT, WITHDRAW, PREFILL)],
)
@pytest.mark.run(order=SuiteOrder.BGP_INGEST_PC_SHM_300K_LONGEVITY)
class TestSinglePeer300KRoutesLongevity(BaseTestSinglePeerPrefixCountClustering):
    """Soak variant of the single peer prefix count flow, on a cluster.

    Reuses the base flow unchanged and only replaces run_scenario, so the peer
    is configured once, the advertise and withdraw cycle is repeated for the
    configured duration, and the peer is removed at the end even if a
    repetition fails.

    Runs against three nodes, as the Robot original does, so every cycle
    checks the prefix count on each member rather than only on the one
    holding the session. There is no standalone form: the soak owns its CI
    job and runs for hours, so a second copy of it would buy nothing.
    """

    test_description = textwrap.dedent(
        """
            **BGP longevity soak of ingesting from 1 iBGP peer**

            Data change counter is NOT used. This suite uses play.py as single \
            iBGP peer which talks to a three-node controller cluster. Test \
            suite checks changes of the example-ipv4-topology on every \
            member. RIB is not examined.

            The BGP peer is configured once, then the advertise and withdraw \
            scenario is repeated for the whole configured duration, failing as \
            soon as any repetition does. The peer configuration is removed at \
            the end.

            singlepeer_pc_shm_300kroutes_longevity: pc - prefix counting. \
            The shard monitoring the name refers to is not ported: the \
            original's shard leader pinning and shard stability check have no \
            equivalent here.
        """
    )

    @pytest.fixture(autouse=True)
    def _captured_logs(self, caplog, request):
        """Keeps pytest's log capture reachable from run_scenario.

        caplog.clear() only empties the handler backing the caplog fixture.
        The logging plugin keeps a second handler whose text becomes the
        report's captured log and is attached to allure-results, so it has to
        be cleared as well or it keeps every record for the whole soak.

        report_handler is private, so it is read without a fallback: a pytest
        bump that renames it fails here, rather than silently leaving the
        clearing off until the soak runs out of memory.

        Args:
            caplog (pytest.LogCaptureFixture): Captured records of this test.
            request (pytest.FixtureRequest): Used to reach the logging plugin.

        Returns:
            None
        """
        self._caplog = caplog
        logging_plugin = request.config.pluginmanager.get_plugin("logging-plugin")
        self._report_handler = logging_plugin.report_handler

    def run_scenario(
        self,
        allure_step_with_separate_logging,
        prefixes_count,
        insert,
        withdraw,
        prefill,
    ):
        """Repeats the ingest cycle for the whole configured duration.

        Each cycle runs under a numbered allure step and logs its number to
        karaf, so a failure hundreds of iterations in can be located.

        The records of an iteration that passed are dropped before the next one
        starts. A soak running for the default 23 hours would otherwise keep
        every record of every iteration in memory, since pytest captures the
        whole call phase at the DEBUG level configured in tox.ini. A failing
        iteration raises before its records are dropped, so the report still
        shows what went wrong.

        Args:
            allure_step_with_separate_logging: Allure step context manager.
            prefixes_count (int): Number of prefixes the speaker advertises.
            insert (int): Prefixes added per update message.
            withdraw (int): Prefixes withdrawn per update message.
            prefill (int): Prefixes advertised before the measured part starts.

        Returns:
            None
        """

        iteration = 0

        def run_ingest_cycle_and_drop_passed_logs():
            """Runs one numbered cycle, keeping its records only if it failed."""
            nonlocal iteration
            iteration += 1
            # A plain allure.step, not allure_step_with_separate_logging: that
            # one captures everything its children log and attaches it again,
            # which would double the per iteration attachments over the soak.
            infra.log_message_to_karaf(f"ROBOT MESSAGE: Starting iteration {iteration}")
            with allure.step(f"iteration_{iteration}"):
                self.run_ingest_cycle(
                    allure_step_with_separate_logging,
                    prefixes_count,
                    insert,
                    withdraw,
                    prefill,
                )
            self._caplog.clear()
            self._report_handler.clear()

        log.info(
            f"Repeating the ingest scenario for {LONGEVITY_TEST_DURATION_IN_SECS}s"
        )
        utils.verify_function_does_not_fail_for_duration(
            LONGEVITY_TEST_DURATION_IN_SECS,
            SCENARIO_INTERVAL,
            run_ingest_cycle_and_drop_passed_logs,
        )
