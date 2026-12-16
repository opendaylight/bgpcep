#
# Copyright (c) 2025 PANTHEON.tech, s.r.o. and others.  All rights reserved.
#
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License v1.0 which accompanies this distribution,
# and is available at http://www.eclipse.org/legal/epl-v10.html
#
# These variables are considered global and immutable, so their names are in ALL_CAPS.
#

from netconf_testlib.variables import NetconfVariables


class Variables(NetconfVariables):
    """
    Defines all global test settings, which can be overridden by environment
    variables.
    """

    BGP_TOOL_PORT: int = 17900
    ODL_BGP_PORT: int = 1790
    RESTCONF_PORT: int = 8181
    RESTCONF_ROOT: str = "rests"
    TOOLS_USER: str = "admin"
    TOOLS_PASSWORD: str = "admin"
    # Java heap for an ODL instance started on its own. The ingest
    # performance suites are sized against this value.
    CONTROLLER_MAX_MEM: str = "8G"
    # Seconds to wait for a started ODL to report it is ready.
    ODL_READY_TIMEOUT: int = 580
    # Java heap per cluster member. Three members share one host, so this
    # is deliberately smaller than the single instance value above.
    CLUSTER_MEMBER_MAX_MEM: str = "4G"
    TEST_DURATION_MULTIPLIER: int = 1
    # How long the longevity soak keeps repeating its scenario. Matches the
    # Robot original, which uses 23h rather than 24h so the CI job is torn
    # down on the same day it starts. Override via the environment to run
    # the suite briefly, e.g. LONGEVITY_TEST_DURATION_IN_SECS=300.
    LONGEVITY_TEST_DURATION_IN_SECS: int = 82800
    TOPOLOGY_URL: str = "rests/data/network-topology:network-topology/topology"
    DEFAULT_PCEP_STATS_UPDATE_INTERVAL: int = 5
    MAX_HTTP_RESPONSE_BODY_LOG_SIZE: int = 500


variables = Variables()
