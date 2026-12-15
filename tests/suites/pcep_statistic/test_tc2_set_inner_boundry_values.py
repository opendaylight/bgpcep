#
# Copyright (c) 2026 PANTHEON.tech, s.r.o. and others.  All rights reserved.
#
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License v1.0 which accompanies this distribution,
# and is available at http://www.eclipse.org/legal/epl-v10.html
#

import logging
import textwrap

import allure
import pytest

from libraries.variables import variables
from suites.suite_order import SuiteOrder


MIN_TIMER_VALUE = 1
MAX_TIMER_VALUE = 65535
ODL_IP = variables.ODL_IP
TOOLS_IP = variables.TOOLS_IP

log = logging.getLogger(__name__)


@pytest.mark.pcep
@pytest.mark.pcep_statistics
@pytest.mark.functional
@pytest.mark.single_device
@pytest.mark.smoke
@pytest.mark.standalone
@pytest.mark.usefixtures("odl_standalone")
@pytest.mark.run(order=SuiteOrder.PCEP_STAT_TC2)
class TestPcepUser:
    pcc_mock_process = None

    @allure.description(
        textwrap.dedent(
            """
            **Ensure system allows to set inner boundary values for delay interval**

            Tests that PCEP statistics timer can be updated to valid boundary \
            values. It tries to set the minimal and maximal allowed values \
            and expects a success response from ODL.
        """
        )
    )
    def test_set_inner_boundry_values(
        self, allure_step_with_separate_logging, set_pcep_stats_timer
    ):

        # Update timer value to lowest possible value.
        set_pcep_stats_timer(
            MIN_TIMER_VALUE,
            step_title="step_set_timer_value_to_lowest_possible",
        )

        # Update timer value to highest possible value.
        set_pcep_stats_timer(
            MAX_TIMER_VALUE,
            step_title="step_set_timer_value_to_highest_possible",
        )
