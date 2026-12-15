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


BELOW_MIN_TIMER_VALUE = 0
ABOVE_MAX_TIMER_VALUE = 65536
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
@pytest.mark.run(order=SuiteOrder.PCEP_STAT_TC3)
class TestPcepUser:
    pcc_mock_process = None

    @allure.description(
        textwrap.dedent(
            """
            **Ensure system rejects outer boundary values for delay interval**

            Tests that PCEP statistics timer can not be updated to values \
            outside allowed range. It tries to set the timer value below \
            min and above max values and expects a failure response from ODL.
        """
        )
    )
    def test_set_outer_boundry_values(
        self, allure_step_with_separate_logging, set_pcep_stats_timer
    ):

        # Update timer to a value below lowest allowed value.
        set_pcep_stats_timer(
            BELOW_MIN_TIMER_VALUE,
            expected_response_code=400,
            step_title="step_set_timer_value_below_min",
        )

        # Update timer to a value above highest allowed value.
        set_pcep_stats_timer(
            ABOVE_MAX_TIMER_VALUE,
            expected_response_code=400,
            step_title="step_set_timer_value_above_max",
        )
