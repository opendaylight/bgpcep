#
# Copyright (c) 2025 PANTHEON.tech, s.r.o. and others.  All rights reserved.
#
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License v1.0 which accompanies this distribution,
# and is available at http://www.eclipse.org/legal/epl-v10.html
#

import base64
import ipaddress
import logging
import struct
import subprocess
from typing import List

import ipaddr
import requests

from controller_testlib import infra
from netconf_testlib import templated_requests
from controller_testlib import utils
from libraries.BgpRpcClient import BgpRpcClient
from libraries.variables import variables

ODL_IP = variables.ODL_IP
RESTCONF_PORT = variables.RESTCONF_PORT
REST_API = variables.REST_API
TOOLS_IP = variables.TOOLS_IP
BGP_RPC_CLIENT = BgpRpcClient(TOOLS_IP)

log = logging.getLogger(__name__)


def set_bgp_neighbour(
    ip: str,
    holdtime: int = 180,
    peer_port: int = 17900,
    rib_instance: str = "example-bgp-rib",
    passive_mode: bool = True,
    host: str = ODL_IP,
) -> requests.Response:
    """Sets BGP neighbour in ODL using RESTCONF.

    Args:
        ip (str): Ip address of BGP neighbour.
        holdtime (int): BGP session hold-time in seconds.
        peer_port (int): BGP peer port number.
        rib_instance (str): BGP RIB isntance name.
        passive_mode (bool): If set to true BGP session
            should be initiated by BGP neighbour,
            otherwise it should be initiated by ODL.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        requests.Response: Requests library response as returned for PUT call.
    """
    passive_mode_mapping = "true" if passive_mode else "false"
    mapping = {
        "IP": ip,
        "HOLDTIME": holdtime,
        "PEER_PORT": peer_port,
        "PASSIVE_MODE": passive_mode_mapping,
        "BGP_RIB_OPENCONFIG": rib_instance,
    }
    response = templated_requests.put_templated_request(
        "variables/bgpuser/bgp_peer", mapping, json=False, host=host
    )

    return response


def set_bgp_neighbours(
    first_neighbour_ip: str,
    count: int,
    holdtime: int = 180,
    peer_port: int = 17900,
    rib_instance: str = "example-bgp-rib",
    passive_mode: bool = True,
    rr_client: bool = False,
    host: str = ODL_IP,
):
    """Sets multiple BGP neighbours in ODL using RESTCONF.

    Ip addresses are assigned to BGP neigbours sequentialy
    (Eg. 127.0.0.1, 127.0.0.2, ...)
    Each neighbour share the same settings, except for ip address.

    Args:
        first_neighbour_ip (str): First ip address from sequention
            used for first neigbour settings.
        count (int): Number of BGP neighours to be set in ODL.
        holdtime (int): BGP session hold-time in seconds.
        peer_port (int): BGP peer port number.
        rib_instance (str): BGP RIB isntance name.
        passive_mode (bool): If set to true BGP session
            should be initiated by BGP neighbour,
            otherwise it should be initiated by ODL.
        rr_client (bool): If set to true the neighbours are configured as
            route-reflector clients, so ODL reflects the routes received from
            one client to all the others.

    Returns:
        None
    """
    passive_mode_mapping = "true" if passive_mode else "false"
    rr_client_mapping = "true" if rr_client else "false"
    for i in range(count):
        ip_address = str(ipaddr.IPAddress(first_neighbour_ip) + i)
        mapping = {
            "IP": ip_address,
            "HOLDTIME": holdtime,
            "PEER_PORT": peer_port,
            "PASSIVE_MODE": passive_mode_mapping,
            "RR_CLIENT": rr_client_mapping,
            "BGP_RIB_OPENCONFIG": rib_instance,
        }
        templated_requests.put_templated_request(
            "variables/bgpuser/ibgp_peers", mapping, json=False, host=host
        )


def set_bgp_peer_group_members(
    peer_group_name: str,
    first_neighbour_ip: str,
    count: int,
    rib_instance: str = "example-bgp-rib",
    host: str = ODL_IP,
):
    """Sets multiple BGP neighbours belonging to the same peer-group.

    IP addresses are assigned to these members sequentially.
    (Eg. 127.0.0.1, 127.0.0.2, ...)

    Args:
        peer_group_name: Name of peer group to which BGP neighbours should be
            assigned.
        first_neighbour_ip (str): First ip address from sequention used for
            first neigbout settings.
        count (int): Number of BGP neighours to be set in ODL.
        rib_instance (str): BGP RIB isntance name.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        None
    """
    for i in range(count):
        ip_address = str(ipaddr.IPAddress(first_neighbour_ip) + i)
        mapping = {
            "IP": ip_address,
            "PEER_GROUP_NAME": peer_group_name,
            "BGP_RIB_OPENCONFIG": rib_instance,
        }
        templated_requests.put_templated_request(
            "variables/bgpuser/bgp_peer_group", mapping, json=False,
        host=host,
    )


def set_bgp_application_peer(
    ip: str, rib_instance: str = "example-bgp-rib", host: str = ODL_IP
) -> requests.Response:
    """Sets BGP neighbour in peer group.

    Args:
        ip (str): Ip address of BGP neighbour.
        rib_instance (str): BGP RIB isntance name.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        requests.Response: Requests library response as returned for PUT call.
    """
    mapping = {"IP": ip, "BGP_RIB_OPENCONFIG": rib_instance}
    response = templated_requests.put_templated_request(
        "variables/bgpuser/bgp_application_peer", mapping, json=False,
        host=host,
    )

    return response


def set_and_verify_bgp_peer_group(
    peer_group_name: str,
    holdtime: int = 180,
    rib_instance: str = "example-bgp-rib",
    passive_mode: bool = True,
    rr_client: bool = False,
    host: str = ODL_IP,
):
    """Sets BGP peer group in ODL using RESTCONF.

    Args:
        peer_group_name (str): Name of the peer group.
        holdtime (int): BGP session hold-time in seconds.
        peer_port (int): BGP peer port number.
        rib_instance (str): BGP RIB isntance name.
        passive_mode (bool): If set to true BGP session
            should be initiated by BGP neighbour,
            otherwise it should be initiated by ODL.
        rr_client(bool): If route reflector should be used.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        requests.Response: Requests library response as returned for PUT call.
    """
    passive_mode_mapping = "true" if passive_mode else "false"
    rr_client_mapping = "true" if rr_client else "false"
    mapping = {
        "PEER_GROUP_NAME": peer_group_name,
        "PASSIVE_MODE": passive_mode_mapping,
        "HOLDTIME": holdtime,
        "RR_CLIENT": rr_client_mapping,
        "BGP_RIB_OPENCONFIG": rib_instance,
    }
    response = templated_requests.put_templated_request(
        "variables/bgpuser/peer_group", mapping, json=False,
        host=host,
    )
    templated_requests.get_templated_request(
        "variables/bgpuser/verify_peer_group.sulfur", mapping, json=True, verify=True,
        host=host,
    )

    return response


def delete_bgp_application_peer(
    ip: str, host: str = ODL_IP
) -> requests.Response:
    """Removes BGP neighbour from peer group.

    Args:
        ip (str): Neighbour ip address.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        requests.Response: Requests library response
            as returned for DELETE call.
    """
    mapping = {"IP": ip, "BGP_RIB_OPENCONFIG": "example-bgp-rib"}
    response = templated_requests.delete_templated_request(
        "variables/bgpfunctional/app_peer", mapping,
        host=host,
    )

    return response


def delete_bgp_neighbour(
    ip: str, rib_instance: str = "example-bgp-rib", host: str = ODL_IP
) -> requests.Response:
    """Removes BGP neighbour from ODL using RESTCONF.

    Args:
        ip (str): Neighbour ip address.
        rib_instance (str): BGP RIB isntance name.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        requests.Response: Requests library response
            as returned for DELETE call.
    """
    mapping = {"IP": ip, "BGP_RIB_OPENCONFIG": rib_instance}
    response = templated_requests.delete_templated_request(
        "variables/bgpuser/bgp_peer", mapping, host=host
    )

    return response


def delete_bgp_neighbours(
    first_neighbour_ip: str,
    count: int,
    rib_instance: str = "example-bgp-rib",
    host: str = ODL_IP,
):
    """Delete multiple BGP neighbours from ODL using RESTCONF.

    BGP neighbours IP addresses are expected to be assigned sequentialy
    (Eg. 127.0.0.1, 127.0.0.2, ...)

    Args:
        first_neighbour_ip (str): First ip address from sequention
            belonging to the first BGP neighbour.
        count (int): Number of BGP neighours to be removed from ODL.
        rib_instance (str): BGP RIB isntance name.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        None
    """
    for i in range(count):
        ip_address = str(ipaddr.IPAddress(first_neighbour_ip) + i)
        delete_bgp_neighbour(ip_address, rib_instance, host=host)


def delete_bgp_peer_group(
    peer_group_name: str,
    rib_instance: str = "example-bgp-rib",
    host: str = ODL_IP,
):
    """Deletes BGP peer group from ODL using RESTCONF.

    Args:
        peer_group_name (str): Name of the peer group.
        rib_instance (str): BGP RIB isntance name.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        requests.Response: Requests library response as returned for PUT call.
    """
    mapping = {
        "PEER_GROUP_NAME": peer_group_name,
        "BGP_RIB_OPENCONFIG": rib_instance,
    }
    response = templated_requests.delete_templated_request(
        "variables/bgpuser/peer_group", mapping,
        host=host,
    )

    return response


def start_bgp_speaker(
    ammount: int,
    insert: int | None = None,
    withdraw: int | None = None,
    prefill: int | None = None,
    update: int | None = None,
    updates: str | None = None,
    firstprefix: str | None = None,
    prefixlen: int | None = None,
    multiplicity: int | None = None,
    my_ip: str = "127.0.0.1",
    my_port: int = 17900,
    peer_ip: str = "127.0.0.1",
    peer_port: int = 1790,
    port: int | None = None,
    as_number: int | None = None,
    listen: bool | None = None,
    bgpls: bool | None = None,
    skipAttr: bool | None = None,
    usepeerip: bool | None = None,
    allf: bool | None = None,
    evpn: bool | None = None,
    mvpn: bool | None = None,
    l3vpn_mcast: bool | None = None,
    rt_constrain: bool | None = None,
    wfr: int | None = None,
    cluster: str | None = None,
    log_level: str | None = None,
    log_file: str = "play.py.out",
) -> subprocess.Popen:
    """Starts play.py script as BGP speaker.

    This script is used for simulating BGP neighbour. It allows to send
    and receive ipv4 prefixes to/from ODL.

    Args:
        ammount (int): Number of ipv4 prefixes to be sent to ODL.
        insert (int): Number of ipv4 prefixes to be added to ODL
            within one message.
        withdraw (int): Number of ipv4 prefixes to be removed to ODL
            within one message.
        prefill (int): Number of ipv4 prefixes to be prefilled in ODL
            before adding or removing other prefixes.
        update (int): Number of ipv4 prefixes to be updated in ODL
            within one message.
        updates (str): 'single' or 'separate' updates for
            NLRI and WITHDRAWN lists
        firstprefix (str): Base prefix for prefix generation.
        prefixlen (int): The prefix lenght.
        multiplicity (int): Number BGP peers to be simulated
            (each with its own ip address).
        my_ip (str): Ip address used by BGP speaker for BGP session.
        my_port (int): Port number used by BGP speaker to bind when creating
            BGP session.
        peer_ip (str): Ip address of BGP peer.
        peer_port (int): Port number of BGP peer.
        port (int): RPC server port.
        as_number (int): Autonomus system number to be used.
        listen (bool): If BGP peering should be initiated by ODL or not.
            (Listen means bgp peer is in passive mode)
        bgpls (bool): If set use LS-NLRI.
        skipAttr (bool): Skip well known attributes for update message.
        usepeerip (bool): Use peerip instead of myip for RPC server.
        allf (bool): Add all supported families without message decoding.
        evpn (bool): Open message includes multiprotocol extension
            capability l2vpn-evpn.
        mvpn (bool): Open message includes Graceful-restart capability,
            containing AFI/SAFIS: IPV4-Unicast, IPV6-Unicast, BGP-LS
        l3vpn_mcast (bool): Open message includes L3VPN-MULTICAST arguments.
        rt_constrain (bool): Open message includes ROUTE-TARGET-CONSTRAIN
            arguments.
        wfr (int): Wait for read timeout.
        cluster (str): Cluster list item identifier.
        log_level (str): Level of logs used by bgp app peer tool.
        log_file (str): Log file name.

    Returns:
        subprocess.Popen: BGP speaker process handler.
    """
    command_parts = [
        f"python tools/fastbgp/play.py --amount {ammount}\
            --myip={my_ip} \
            --myport={my_port} \
            --peerip={peer_ip} \
            --peerport={peer_port}"
    ]

    if insert is not None:
        command_parts.append(f"--insert={insert}")
    if withdraw is not None:
        command_parts.append(f"--withdraw={withdraw}")
    if prefill is not None:
        command_parts.append(f"--prefill={prefill}")
    if update is not None:
        command_parts.append(f"--update={update}")
    if updates is not None:
        command_parts.append(f"--updates={updates}")
    if firstprefix is not None:
        command_parts.append(f"--firstprefix={firstprefix}")
    if prefixlen is not None:
        command_parts.append(f"--prefixlen={prefixlen}")
    if multiplicity is not None:
        command_parts.append(f"--multiplicity={multiplicity}")
    if listen:
        command_parts.append("--listen")
    if port:
        command_parts.append(f"--port={port}")
    if as_number:
        command_parts.append(f"--asnumber={as_number}")
    if bgpls is not None:
        command_parts.append(f"--bgpls {bgpls}")
    if skipAttr:
        command_parts.append("--skipattr")
    if usepeerip:
        command_parts.append("--usepeerip")
    if allf:
        command_parts.append("--allf")
    if evpn:
        command_parts.append("--evpn")
    if mvpn:
        command_parts.append("--mvpn")
    if l3vpn_mcast:
        command_parts.append("--l3vpn_mcast")
    if rt_constrain:
        command_parts.append("--rt_constrain")
    if cluster is not None:
        command_parts.append(f"--cluster {cluster}")
    if wfr is not None:
        command_parts.append(f"--wfr {wfr}")
    if log_level:
        command_parts.append(f"--{log_level}")

    command_parts.append(f"--results bgp.csv >tmp/{log_file} 2>&1")

    process = infra.shell(" ".join(command_parts), run_in_background=True)

    return process



def start_bgp_speaker_and_verify_connected(
    speaker_ips: str | List[str] = "127.0.0.1",
    retry_count: int = 7,
    interval: int = 2,
    verify_host: str = ODL_IP,
    *args,
    **kwargs,
) -> subprocess.Popen:
    """Starts bgp speaker and verifies if was successfully conncted.

    Args:
        speaker_ips (str): (str | List[str]): Single or list of BGP speaker
            ip addresses if manypeer scenario.
        retry_count (int): Maximum number of retries to see the speaker
            connected.
        interval (int): Number of seconds to wait between retries.
        verify_host (str): Node whose RIB is read to see the session. Only
            the member holding the session has the peer when the RIB is not
            replicated, so those suites pass that member.
        *args: Bgp speaker positional arguments.
        **kwargs: Bgp speaker keyword arguments.

    Returns:
        subprocess.Popen: BGP speaker process handler.
    """
    bgp_speaker_process = start_bgp_speaker(*args, **kwargs)
    try:
        utils.wait_until_function_pass(
            retry_count,
            interval,
            verify_bgp_speaker_connected,
            speaker_ips=speaker_ips,
            connected=True,
            host=verify_host,
        )
    except Exception as e:
        stop_bgp_speaker(bgp_speaker_process, gracefully=False)
        raise e
    return bgp_speaker_process


def start_bgp_speaker_with_verify_and_retry(
    retries: int = 3,
    speaker_ips: str | List[str] = "127.0.0.1",
    verify_host: str = ODL_IP,
    *args,
    **kwargs,
) -> subprocess.Popen:
    """Retries to start BGP speaker multiple times until it is connected.

    Args:
        retries (int): Number of retries to start the BGP speaker.
        speaker_ip (str): (str | List[str]): Single or list of BGP speaker
            ip addresses if manypeer scenario.
        verify_host (str): Node whose RIB is read to see the session.
        *args: Bgp speaker positional arguments.
        **kwargs: Bgp speaker keyword arguments.

    Returns:
        subprocess.Popen: BGP speaker process handler.
    """
    bgp_speaker_process = utils.wait_until_function_pass(
        retry_count=retries,
        interval=1,
        function=start_bgp_speaker_and_verify_connected,
        speaker_ips=speaker_ips,
        verify_host=verify_host,
        *args,
        **kwargs,
    )

    return bgp_speaker_process


def stop_bgp_speaker(process: subprocess.Popen, gracefully=True):
    """New param gracefully Stop BGP speaker process by sending SIGINT signal.

    Args:
        process (subprocess.Popen): BGP speaker process handler.

    Returns:
        None
    """
    log.info(f"Killing bgp speaker process with PID {process.pid}")
    infra.stop_process_by_pid(process.pid, gracefully=gracefully)
    # dump BGP speaker logs
    rc, stdout = infra.shell("cat tmp/play.py.out")
    log.debug(f"Bgp speaker output: {stdout=}")


def kill_all_bgp_speakers():
    """Stop BGP speaker process by sending SIGKILL signal.

    Args:
        None

    Returns:
        None
    """
    infra.shell(
        "ps axf | grep exabgp | grep -v grep | awk '{print \"kill -9 \" $1}' | sh"
    )


def verify_bgp_speaker_connected(
    speaker_ips: str = "127.0.0.2",
    connected: bool = True,
    host: str = ODL_IP,
) -> requests.Response:
    """Check if BGP session has been successfylly established.

    Args:
        speaker_ip (str): BP speaker ip address.
        connected (bool): It True, expect to be connected,
            if False expect to not be connected.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        requests.Response: Requests library response as returned for GET call.
    """
    expected_response_code = 200 if connected else 404
    if isinstance(speaker_ips, str):
        speaker_ips = [speaker_ips]
    for speaker_ip in speaker_ips:
        templated_requests.get_from_uri(
            f"rests/data/bgp-rib:bgp-rib/rib=example-bgp-rib/"
            f"peer=bgp:%2F%2F{speaker_ip}?content=nonconfig",
            expected_code=expected_response_code,
            host=host,
        )


def start_bgp_app_peer(
    count: int | None = None,
    command: str = "post",
    prefix: str = "8.0.0.0",
    prefix_len: int = 28,
    uri: str = (
        "data/bgp-rib:application-rib=10.0.0.10/tables=bgp-types%3A"
        "ipv4-address-family,bgp-types%3Aunicast-subsequent-address-family"
    ),
    log_level: str = "info",
    log_file: str = "bgp_app_peer.log",
    host: str = ODL_IP,
    timeout: int = 1200,
) -> tuple[int, str]:
    """Starts bgp_app_peer.py for manipulating BGP neighbour rib table.

    This script is used for injecting and removing ipv4 prefixes
    directly to/from BGP neighour rib table in ODL using RESTCONF.

    Args:
        count (int): Number of ipv4 prefixes to be changed in ODL.
        command (str): Operation to be executed on these prefixes. (Could be: ...)
        prefix (int): Value of first prefix from sequence.
        prefix_len (int): Lenght of ip prefixes.
        uri (str): URI which should be used in RESTCONF call
            for manipulating prefixes in ODL rib table.
        log_level (str): Level of logs used by bgp app peer tool.
        log_file (str): Log file name.
        timoeout (int): Timeout in seconds after which the test tool
            should be stopped if it did not finish.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        tuple[int, str]: Return code and standart ouput generated by
            the bgp app peer test tool.
    """
    rc, output = infra.shell(
        f"python tools/fastbgp/bgp_app_peer.py \
            {'--count ' +  str(count) if count is not None else ''}\
            --host {host} \
            --port {RESTCONF_PORT} \
            --command {command} \
            --prefix {prefix} \
            --prefixlen {prefix_len} \
            {'--' + log_level + ' ' if log_level is not None else ''} \
            --uri {uri} \
            --xml tools/fastbgp/ipv4-routes-template.xml \
            --logfile tmp/{log_file}",
        timeout=timeout,
        run_in_background=False,
        check_rc=True,
    )

    return rc, output


def start_exabgp(cfg_file: str, log_file: str | None = None) -> subprocess.Popen:
    """Starts exabgp peer simulator.

    This python package is used for simulating BGP neighbour.

    Args:
        cfg_file (str): Exabgp configuration file path.
        log_file (str): Log file path.

    Returns:
        subprocess.Popen: Exabgp process handler.
    """
    command = f"env exabgp.tcp.port=1790 exabgp --debug {cfg_file}"

    if log_file:
        command += f" > tmp/{log_file}"

    process = infra.shell(command, run_in_background=True)

    return process


def verify_exabgp_connection(
    exabgp_ips: str | List[str],
    expect_connected: bool = True,
    host: str = ODL_IP,
):
    """Checks peer presence in operational datastore.
    Args:
        exabgp_ips (str | List[str]): Single or list of exabgp ip addresses
            if manypeer scenario.
        expect_connected(bool): Flag indicating of it is expected that the BGP
            session between exbgp and ODL was successfully created.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        bool: Flag indicating if exabgp was successfully connected to ODL.
    """
    expected_code = 200 if expect_connected else 404
    # if single value provided convert it to a list
    if isinstance(exabgp_ips, str):
        exabgp_ips = [exabgp_ips]
    for exabgp_ip in exabgp_ips:
        uri = (
            "rests/data/bgp-rib:bgp-rib/rib=example-bgp-rib/"
            f"peer=bgp%3A%2F%2F{exabgp_ip}?content=nonconfig"
        )
        templated_requests.get_from_uri(uri, expected_code=expected_code, host=host)


def start_exabgp_and_verify_connected(
    cfg_file: str, exabgp_ips: str | List[str], log_file=None, expect_connected=True
) -> subprocess.Popen:
    """Starts exabgp and verifies if was successfully conncted.

    Args:
        cfg_file (str): Exabgp configuration file path.
        exabgp_ips (str | List[str]): Single or list of exabgp ip addresses
            if manypeer scenario.
        log_file (str): Log file path.
        expect_connected(bool): Flag indicating of it is expected that the BGP
            session between exbgp and ODL was successfully created.

    Returns:
        subprocess.Popen: Exabgp process handler.
    """
    exabgp_process = start_exabgp(cfg_file, log_file=log_file)
    if expect_connected:
        utils.wait_until_function_pass(
            10,
            3,
            verify_exabgp_connection,
            exabgp_ips=exabgp_ips,
            expect_connected=True,
        )
    else:
        utils.verify_function_never_passes_within_timeout(
            14,
            2,
            verify_exabgp_connection,
            exabgp_ips=exabgp_ips,
            expect_connected=True,
        )
    return exabgp_process


def stop_exabgp(process: subprocess.Popen, gracefully: bool = True):
    """Stop exabgp process by sending SIGINT signal.

    Args:
        process (subprocess.Popen): Exabgp process handler.
        gracefully (bool): Determines which signal should be sent
            to stop process.

    Returns:
        None
    """
    stdout = process.stdout
    log.debug(f"Exabgp stdout:\n{stdout}")
    log.info(f"Killing exabgp process with PID {process.pid}")
    infra.stop_process_by_pid(process.pid, gracefully=gracefully, timeout=150)


def start_gobgp(
    gobgp_path: str,
    cfg_file: str,
    log_file: str = "gobgp.log",
    grpc_address: str = ":50051",
) -> subprocess.Popen:
    """Start Gobgp peer simulator.

    Args:
        gobgp_path: Gobgp executable file path.
        cfg_file: Gobpg configuration file path.
        log_file: Log file name.

    Returns:
        subprocess.Popen: Gobgp process handler.
    """
    command = (
        f"{gobgp_path} -l debug -f {cfg_file} --api-hosts={grpc_address}"
        f" > tmp/{log_file}"
    )

    process = infra.shell(command, run_in_background=True)

    return process


def verify_gobgp_connection(
    gobgp_ip: str, expect_connected: bool = True, host: str = ODL_IP
):
    """Checks peer presence in operational datastore.
    Args:
        exabgp_ip (str): Exabgp ip address.
        expect_connected(bool): Flag indicating of it is expected that the BGP
            session between exbgp and ODL was successfully created.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        bool: Flag indicating if exabgp was successfully connected to ODL.
    """
    expected_code = (
        templated_requests.ALLOWED_STATUS_CODE
        if expect_connected
        else templated_requests.DENIED_STATUS_CODE
    )
    uri = (
        f"rests/data/bgp-rib:bgp-rib/rib=example-bgp-rib/"
        f"peer=bgp%3A%2F%2F{gobgp_ip}?content=nonconfig"
    )
    templated_requests.get_from_uri(uri, expected_code=expected_code, host=host)


def start_gobgp_and_verify_connected(
    gobgp_path: str,
    cfg_file: str,
    exabgp_ips: str,
    log_file: str = "gobgp.log",
    grpc_address: str = ":50051",
) -> subprocess.Popen:
    """Starts exabgp and verifies if was successfully conncted.

    Args:
        gobgp_path: Gobgp executable file path.
        cfg_file: Gobpg configuration file path.
        gobgp_ip (str): Gobgp ip address.
        gobgp_ips (str | List[str]): Single or list of gobgp ip addresses
            if manypeer scenario.

    Returns:
        subprocess.Popen: Exabgp process handler.
    """
    gobgp_process = start_gobgp(gobgp_path, cfg_file, log_file, grpc_address)
    utils.wait_until_function_pass(
        5, 5, verify_exabgp_connection, exabgp_ips=exabgp_ips, expect_connected=True
    )

    return gobgp_process


def stop_gobgp(process: subprocess.Popen):
    """Stop exabgp process by sending SIGINT signal.

    Args:
        process (subprocess.Popen): Gobgp process handler.

    Returns:
        None
    """
    stdout = process.stdout
    log.debug(f"Gobgp stdout:\n{stdout}")
    log.info(f"Killing gobgp process with PID {process.pid}")
    infra.stop_process_by_pid(process.pid, gracefully=True)


def play_to_odl_non_removal_template(
    to_test: str, dir: str, peers_count=1, host: str = ODL_IP
):
    """Send custom announce hex from play to ODL without withdrawing.

    Args:
        to_test (str): Scenario to test.
        dir (str): Directory containing hex values.
        peers_count (int): Number of peers for manypeers scenario.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        None
    """
    announce_hex = infra.get_file_content(f"{dir}/{to_test}/announce_{to_test}.hex")
    bgp_rpc_client = BgpRpcClient(TOOLS_IP)
    bgp_rpc_client.play_clean()
    for peer_id in range(peers_count):
        bgp_rpc_client.play_send(announce_hex, peer_id=peer_id)
    mapping = {"PATH": "loc-rib", "BGP_RIB": "example-bgp-rib"}
    utils.wait_until_function_pass(
        3,
        2,
        templated_requests.get_templated_request,
        f"{dir}/{to_test}/rib",
        mapping,
        json=True,
        verify=True,
        host=host,
    )


def odl_to_play_template(
    to_test: str, dir: str, remove: bool = True, peers_count=1, host: str = ODL_IP
):
    """Send custom announce hex from ODL to play.

    Args:
        to_test (str): Scenario to test.
        dir (str): Directory containing hex values.
        remove (bool) Flag indicating if play should be first cleaned from
            previous message.
        peers_count (int): Number of peers for manypeers scenario.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        None
    """
    announce_hex = infra.get_file_content(f"{dir}/{to_test}/announce_{to_test}.hex")
    announce_hex = announce_hex.strip()
    withdraw_hex = infra.get_file_content(f"{dir}/{to_test}/withdraw_{to_test}.hex")
    withdraw_hex = withdraw_hex.strip()
    try:
        if remove:
            BGP_RPC_CLIENT.play_clean()
        mapping = {"IP": ODL_IP, "BGP_RIB": "example-bgp-rib"}
        templated_requests.post_templated_request(
            f"{dir}/{to_test}/app", mapping, json=False, host=host
        )
        for peer_id in range(peers_count):
            update_messag = utils.wait_until_function_pass(
                3, 2, get_update_message, peer_id
            )
            verify_two_hex_messages_are_equal(update_messag, announce_hex)
        BGP_RPC_CLIENT.play_clean()
        remove_configured_routes(to_test, dir)
        for peer_id in range(peers_count):
            update_messag = utils.wait_until_function_pass(
                3, 2, get_update_message, peer_id
            )
            verify_two_hex_messages_are_equal(update_messag, withdraw_hex)
    finally:
        utils.run_function_ignore_errors(remove_configured_routes, to_test, dir)


def play_to_odl_template(
    to_test: str, dir: str, ipv: str = "ipv4", peer_id=0, host: str = ODL_IP
):
    """Send custom announce hex from ODL to play and check changes in
    rib tables.

    Args:
        to_test (str): Scenario to test.
        dir (str): Directory containing hex values.
        ipv (str) Ip version ipv4 or ipv6.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        None
    """
    peer_ip = f"127.0.1.{peer_id}"
    adj_rib_in = {
        "PATH": f"peer=bgp:%2F%2F{peer_ip}/adj-rib-in",
        "BGP_RIB": "example-bgp-rib",
    }
    effective_rib_in = {
        "PATH": f"peer=bgp:%2F%2F{peer_ip}/effective-rib-in",
        "BGP_RIB": "example-bgp-rib",
    }
    loc_rib = {"PATH": f"loc-rib", "BGP_RIB": "example-bgp-rib"}
    announce_hex = infra.get_file_content(f"{dir}/{to_test}/announce_{to_test}.hex")
    withdraw_hex = infra.get_file_content(f"{dir}/{to_test}/withdraw_{to_test}.hex")
    try:
        BGP_RPC_CLIENT.play_clean()
        BGP_RPC_CLIENT.play_send(announce_hex, peer_id)
        utils.wait_until_function_pass(
            3,
            2,
            templated_requests.get_templated_request,
            f"{dir}/{to_test}/rib",
            mapping=adj_rib_in,
            verify=True,
            host=host,
        )
        utils.wait_until_function_pass(
            3,
            2,
            templated_requests.get_templated_request,
            f"{dir}/{to_test}/rib",
            mapping=effective_rib_in,
            verify=True,
            host=host,
        )
        utils.wait_until_function_pass(
            3,
            2,
            templated_requests.get_templated_request,
            f"{dir}/{to_test}/rib",
            mapping=loc_rib,
            verify=True,
            host=host,
        )
        BGP_RPC_CLIENT.play_send(withdraw_hex, peer_id)
        utils.wait_until_function_pass(
            3,
            2,
            templated_requests.get_templated_request,
            f"{dir}/empty_routes/{ipv}",
            mapping=loc_rib,
            verify=True,
            host=host,
        )
    finally:
        BGP_RPC_CLIENT.play_send(withdraw_hex, peer_id)


def get_update_message(peer_id: int = 0) -> str:
    """Returns hex update message.
    Args:
        peer_id (int): Peer order number for manypeers scenario.

    Returns:
        str: Update message received by play script.
    """
    update_message = BGP_RPC_CLIENT.play_get(peer_id=peer_id)
    assert update_message, "Expected update message to be returned"

    return update_message


def remove_configured_routes(
    to_test: str, dir: str, host: str = ODL_IP
) -> requests.Response:
    """Removes the route if present.

    Args:
        to_test (str): Scenario to test.
        dir (str): Directory containing hex values.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        requests.Response: Requests library response as returned for DELETE call.
    """
    mapping = {"IP": ODL_IP, "BGP_RIB": "example-bgp-rib"}
    response = templated_requests.delete_templated_request(
        f"{dir}/{to_test}/app", mapping, host=host
    )

    return response


def check_example_ipv4_topology_content(
    string_to_check: str = "", host: str = ODL_IP
):
    """Check the example-ipv4-topology content for string

    Args:
        string_to_check (str): String expected to be found in topology.
        host (str): Node to send the request to. Defaults to ODL_IP, which
            is node 1 in a cluster and the only node otherwise; pass another
            address from variables.CLUSTER_MEMBER_IPS to target a different
            cluster member.

    Returns:
        None
    """
    response = templated_requests.get_from_uri(
        uri=(
            f"{REST_API}/network-topology:network-topology/"
            f"topology=example-ipv4-topology?content=nonconfig"
        ),
        host=host,
    )
    log.info(response.status_code)
    log.info(response.text)
    assert (
        string_to_check in response.text
    ), f"Example ipv4 topology does not contain {string_to_check}"


def count_key_value_pairs(file_name: str, keyword: str, value: str = ""):
    """Check file for key value pairs and returns number of occurences

    It can be searched by either 'keyword' only or by both
    'keyword' and 'value'. It is not mandatory to have equal sign (=) between
    these value.

    Args:
        file_name (str): Text file name to be checked.
        keyword (str): Key part of the expected key-value pair.
        value (str): Value part of the expected key-value pair.

    Returns:
        int: number of occurences of the key value pairs.
    """
    rc, output_log = infra.shell(f"grep '{keyword}' {file_name} | grep -c {value}")
    return int(output_log)


def verify_two_hex_messages_are_equal(hex1: str, hex2: str):
    """Verifies two hex messages are equal even in case, their arguments are
    misplaced. Compares length of the hex messages and sums hex messages
    arguments as integers and compares results.

    Args:
        hex1 (str): First hex value for comparison.
        hex2 (str): Second hex value for comparison.

    Returns:
        requests.Response: Requests library response as returned for DELETE call.
    """
    assert len(hex1) == len(hex2), (
        f"Hex values are different, they do not have the same lenght: "
        f"{hex1=} {hex2=} {len(hex1)} != {len(hex2)}"
    )
    bgp_rpc_client = BgpRpcClient(TOOLS_IP)
    hex1_sum = bgp_rpc_client.sum_hex_message(hex1)
    hex2_sum = bgp_rpc_client.sum_hex_message(hex2)
    assert hex1_sum == hex2_sum, (
        f"Hex values are different, their sum values are different: "
        "{hex1=} {hex2=} {hex1_sum} != {hex2_sum}"
    )


def check_example_bgp_rib_does_not_contain(substr: str, host: str = ODL_IP):
    uri = f"rests/data/bgp-rib:bgp-rib/rib=example-bgp-rib?content=nonconfig"
    response = templated_requests.get_from_uri(uri, host=host)
    assert substr not in response.text, (
        f"Did not expect {substr} to be present in example-bgp-rib config:\n"
        f"{response.text}"
    )


def compute_srv6_sid_route_key(
    identifier: int, router_id: str, sid: str = "2001:db8::1"
) -> str:
    """Return the route key of an SRv6 SID NLRI.

    The key is the base64 encoded NLRI as ODL serializes it: Protocol-ID
    Direct, the identifier, Local Node Descriptors with AS number 64496
    (512) and the IGP Router-ID (515), and an SRv6 SID Information TLV
    (518) carrying the SID.

    Args:
        identifier (int): Link-State NLRI identifier.
        router_id (str): IGP Router-ID as an IPv4 address.
        sid (str): SRv6 SID.

    Returns:
        str: Base64 encoded route key.
    """
    node_descriptors = (
        struct.pack(">HHI", 512, 4, 64496)
        + struct.pack(">HH", 515, 4)
        + ipaddress.IPv4Address(router_id).packed
    )
    sid_bytes = ipaddress.IPv6Address(sid).packed
    nlri = (
        struct.pack(">BQ", 4, identifier)
        + struct.pack(">HH", 256, len(node_descriptors))
        + node_descriptors
        + struct.pack(">HH", 518, len(sid_bytes))
        + sid_bytes
    )
    return base64.b64encode(struct.pack(">HH", 6, len(nlri)) + nlri).decode()
