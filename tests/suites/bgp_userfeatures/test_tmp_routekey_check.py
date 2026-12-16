#
# TEMPORARY CHECK - NOT FOR COMMIT.
#
# Shows how ODL builds the BGP-LS route-key for:
#   * SRv6 SID NLRI (type 6, RFC 9514) - two different SIDs from the same node,
#   * IPv4 Prefix NLRI (type 3) with SR-MPLS Prefix-SID (TLV 1158).
#
# play.py is started with --amount 0, so it only opens the BGP-LS session.
# Hand-built UPDATE messages are then injected through its XML-RPC "send"
# method and loc-rib / effective-rib-in are read after each one. Everything
# (sent hex, decoded message, GET requests and responses) is attached to the
# Allure report.
#
# Run:  tox -e integration-tests -- suites/bgp_userfeatures/test_tmp_routekey_check.py
# View: allure serve allure-results
#

import base64
import json
import logging
import struct
import textwrap
import time
import xmlrpc.client

import allure
import pytest
import requests

from libraries import bgp
from controller_testlib import infra
from netconf_testlib import templated_requests
from controller_testlib import utils
from libraries.variables import variables

ODL_IP = variables.ODL_IP
TOOLS_IP = variables.TOOLS_IP
BGP_PEER_LOG_FILE = "tmp/bgp_peer.log"
PLAY = (
    f"python3 tools/fastbgp/play.py --amount 0 --myip={TOOLS_IP} "
    f"--myport={variables.BGP_TOOL_PORT} --peerip={ODL_IP} "
    f"--peerport={variables.ODL_BGP_PORT} --debug --logfile {BGP_PEER_LOG_FILE} "
    f"--bgpls True 2>&1 >{BGP_PEER_LOG_FILE}"
)
TABLE = (
    "tables=bgp-linkstate:linkstate-address-family,"
    "bgp-linkstate:linkstate-subsequent-address-family/"
    "bgp-linkstate:linkstate-routes?content=nonconfig"
)
RIB = "rests/data/bgp-rib:bgp-rib/rib=example-bgp-rib"
LOC_RIB_URI = f"{RIB}/loc-rib/{TABLE}"
EFF_RIB_URI = f"{RIB}/peer=bgp%3A%2F%2F{TOOLS_IP}/effective-rib-in/{TABLE}"
HEADERS = {"Accept": "application/yang-data+json"}
WAIT_AFTER_SEND = 15
NODE_AS = 64496
NODE_IGP_ROUTER_ID = bytes([127, 0, 1, 0])
LS_IDENTIFIER = 1

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------
# Message construction
# --------------------------------------------------------------------------


def tlv(t: int, value: bytes) -> bytes:
    return struct.pack(">HH", t, len(value)) + value


# Local Node Descriptors: AS 64496 + IGP Router-ID 127.0.1.0
NODE = tlv(256, tlv(512, struct.pack(">I", NODE_AS)) + tlv(515, NODE_IGP_ROUTER_ID))


def srv6_nlri(sid_last: int) -> bytes:
    """SRv6 SID NLRI (type 6), protocol 4 (Direct), SID 2001:db8::<sid_last>."""
    sid = bytes.fromhex("20010db8") + bytes(11) + bytes([sid_last])
    body = b"\x04" + struct.pack(">Q", LS_IDENTIFIER) + NODE + tlv(518, sid)
    return struct.pack(">HH", 6, len(body)) + body


def prefix_nlri(third_octet: int) -> bytes:
    """IPv4 Prefix NLRI (type 3), protocol 3 (OSPFv2), 10.0.<x>.0/24."""
    body = (
        b"\x03"
        + struct.pack(">Q", LS_IDENTIFIER)
        + NODE
        + tlv(265, bytes([24, 10, 0, third_octet]))
    )
    return struct.pack(">HH", 3, len(body)) + body


# SRv6 Endpoint Behavior (1250): behavior 1 (End), flags 0, algo 0
# SRv6 SID Structure (1252): LB 48, LN 16, Fun 16, Arg 0
SRV6_ATTR = tlv(1250, b"\x00\x01\x00\x00") + tlv(1252, bytes([48, 16, 16, 0]))


def prefix_sid_attr(index: int) -> bytes:
    """Prefix-SID TLV 1158: flags 0 (index), algorithm 0, reserved, 4-byte index."""
    return tlv(1158, b"\x00\x00\x00\x00" + struct.pack(">I", index))


def update(nlri: bytes, ls_attr: bytes) -> str:
    mp_reach = b"\x40\x04\x47\x04" + bytes([192, 0, 2, 1]) + b"\x00" + nlri
    attrs = (
        b"\x40\x01\x01\x00"  # ORIGIN IGP
        + b"\x40\x02\x06\x02\x01"
        + struct.pack(">I", NODE_AS)  # AS_PATH
        + b"\x40\x05\x04"
        + struct.pack(">I", 100)  # LOCAL_PREF
        + b"\x80\x0e"
        + bytes([len(mp_reach)])
        + mp_reach  # MP_REACH_NLRI
        + b"\x80\x1d"
        + bytes([len(ls_attr)])
        + ls_attr  # BGP-LS Attribute
    )
    body = b"\x02" + b"\x00\x00" + struct.pack(">H", len(attrs)) + attrs
    return (b"\xff" * 16 + struct.pack(">H", 18 + len(body)) + body).hex()


def describe_nlri(nlri: bytes) -> str:
    """Human readable breakdown of the NLRI, TLV by TLV."""
    nlri_type, length = struct.unpack(">HH", nlri[:4])
    proto = nlri[4]
    ident = struct.unpack(">Q", nlri[5:13])[0]
    lines = [
        f"NLRI type {nlri_type} ({'SRv6 SID' if nlri_type == 6 else 'IPv4 Prefix'}),"
        f" length {length}",
        f"  protocol-id {proto}, identifier {ident}",
    ]
    pos = 13
    while pos < len(nlri):
        t, ln = struct.unpack(">HH", nlri[pos : pos + 4])
        val = nlri[pos + 4 : pos + 4 + ln]
        lines.append(f"  TLV {t} len {ln}: {val.hex()}")
        if t == 256:
            sp = 0
            while sp < len(val):
                st, sl = struct.unpack(">HH", val[sp : sp + 4])
                lines.append(f"    sub-TLV {st} len {sl}: {val[sp + 4 : sp + 4 + sl].hex()}")
                sp += 4 + sl
        pos += 4 + ln
    lines.append(f"\nNLRI hex:            {nlri.hex()}")
    lines.append(f"Expected route-key:  {base64.b64encode(nlri).decode()}")
    lines.append("  (route-key = base64 of the whole NLRI, if ODL keys on all descriptors)")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# RIB helpers
# --------------------------------------------------------------------------


def get_routes(uri: str, name: str) -> list:
    """GET linkstate routes and attach request + response to the report."""
    response = templated_requests.get_from_uri(uri, HEADERS, expected_code=[200, 404, 409])
    allure.attach(
        f"GET {templated_requests.restconf_base_url()}/{uri}\n\n"
        f"HTTP {response.status_code}\n\n{response.text}",
        name=f"{name}: GET request and response",
        attachment_type=allure.attachment_type.TEXT,
    )
    if response.status_code != 200:
        return []
    return response.json()["bgp-linkstate:linkstate-routes"].get("linkstate-route", [])


def summarize(routes: list) -> list:
    out = []
    for r in routes:
        entry = {
            "route-key": r["route-key"],
            "route-key-hex": base64.b64decode(r["route-key"]).hex(),
        }
        if "srv6-sid-descriptors" in r:
            entry["type"] = "srv6-sid"
            entry["srv6-sid"] = base64.b64decode(
                r["srv6-sid-descriptors"]["srv6-sid"]
            ).hex()
        else:
            entry["type"] = "prefix"
            entry["prefix"] = r.get("prefix-descriptors", {}).get(
                "ip-reachability-information"
            )
            entry["sr-prefix"] = (
                r.get("attributes", {}).get("prefix-attributes", {}).get("sr-prefix")
            )
        out.append(entry)
    return out


def wait_for_restconf():
    """karaf.log may contain a stale 'System ready' line, so poll RESTCONF too."""
    url = f"{templated_requests.restconf_base_url()}/{RIB}?content=nonconfig"
    for _ in range(120):
        try:
            resp = requests.get(
                url, auth=(variables.ODL_USER, variables.ODL_PASSWORD), timeout=5
            )
            if resp.status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(5)
    pytest.fail("ODL RESTCONF / example-bgp-rib not ready")


STEPS = [
    ("step_1_srv6_sid_2001_db8__1", "SRv6 SID 2001:db8::1", srv6_nlri(1), SRV6_ATTR),
    (
        "step_2_srv6_sid_2001_db8__2",
        "SRv6 SID 2001:db8::2 (same node + identifier)",
        srv6_nlri(2),
        SRV6_ATTR,
    ),
    (
        "step_3_ipv4_prefix_10_0_0_0_index_100",
        "IPv4 prefix 10.0.0.0/24, Prefix-SID index 100",
        prefix_nlri(0),
        prefix_sid_attr(100),
    ),
    (
        "step_4_ipv4_prefix_10_0_1_0_index_101",
        "IPv4 prefix 10.0.1.0/24, Prefix-SID index 101",
        prefix_nlri(1),
        prefix_sid_attr(101),
    ),
    (
        "step_5_ipv4_prefix_10_0_0_0_index_200",
        "IPv4 prefix 10.0.0.0/24 again, Prefix-SID index 200",
        prefix_nlri(0),
        prefix_sid_attr(200),
    ),
]


@pytest.mark.usefixtures("odl_standalone")
@pytest.mark.usefixtures("teardown_kill_all_running_play_script_processes")
class TestTmpRoutekeyCheck:
    bgp_speaker_process = None

    @allure.description(
        textwrap.dedent(
            """
            **Temporary check of BGP-LS route-keys.**

            Same node (AS 64496, IGP Router-ID 127.0.1.0, identifier 1) advertises
            two SRv6 SID NLRIs with different SIDs, then IPv4 Prefix NLRIs with
            SR-MPLS Prefix-SID. After each UPDATE, loc-rib and the peer's
            effective-rib-in are read to see which routes ODL keeps and with
            which route-key.
            """
        )
    )
    def test_routekeys(self, allure_step_with_separate_logging):
        with allure_step_with_separate_logging("step_wait_for_restconf"):
            wait_for_restconf()

        with allure_step_with_separate_logging("step_configure_ibgp_peer"):
            templated_requests.put_templated_request(
                "variables/bgpuser/bgp_peer",
                {
                    "IP": TOOLS_IP,
                    "HOLDTIME": 180,
                    "PEER_PORT": variables.BGP_TOOL_PORT,
                    "PASSIVE_MODE": "true",
                    "BGP_RIB_OPENCONFIG": "example-bgp-rib",
                },
                json=False,
            )

        with allure_step_with_separate_logging("step_connect_bgp_peer"):
            allure.attach(PLAY, name="play.py command", attachment_type=allure.attachment_type.TEXT)
            self.bgp_speaker_process = infra.shell(PLAY, run_in_background=True)
            utils.verify_process_did_not_stop_immediately(self.bgp_speaker_process.pid)
            time.sleep(10)
            get_routes(LOC_RIB_URI, "loc-rib before any UPDATE")

        rpc = xmlrpc.client.ServerProxy(f"http://{TOOLS_IP}:8000")
        overview = []
        for step_name, label, nlri, ls_attr in STEPS:
            with allure_step_with_separate_logging(step_name):
                msg = update(nlri, ls_attr)
                allure.attach(
                    f"{label}\n\nUPDATE hex (sent via play.py XML-RPC send()):\n{msg}\n\n"
                    f"{describe_nlri(nlri)}\n\nBGP-LS Attribute (29): {ls_attr.hex()}",
                    name="Sent UPDATE",
                    attachment_type=allure.attachment_type.TEXT,
                )
                log.info("Sending %s: %s", label, msg)
                rpc.send(msg)
                time.sleep(WAIT_AFTER_SEND)

                loc = summarize(get_routes(LOC_RIB_URI, "loc-rib"))
                eff = summarize(get_routes(EFF_RIB_URI, "effective-rib-in"))
                summary = {"step": label, "loc-rib": loc, "effective-rib-in": eff}
                overview.append(summary)
                allure.attach(
                    json.dumps(summary, indent=2),
                    name="Summary (route-keys and SIDs)",
                    attachment_type=allure.attachment_type.JSON,
                )

        with allure_step_with_separate_logging("step_overview"):
            allure.attach(
                json.dumps(overview, indent=2),
                name="Overview of all steps",
                attachment_type=allure.attachment_type.JSON,
            )

        with allure_step_with_separate_logging("step_disconnect_bgp_peer"):
            bgp.stop_bgp_speaker(self.bgp_speaker_process)
            try:
                with open(BGP_PEER_LOG_FILE) as f:
                    allure.attach(
                        f.read(),
                        name="play.py log",
                        attachment_type=allure.attachment_type.TEXT,
                    )
            except OSError:
                log.warning("Could not read %s", BGP_PEER_LOG_FILE)

        with allure_step_with_separate_logging("step_deconfigure_ibgp_peer"):
            templated_requests.delete_templated_request(
                "variables/bgpuser/bgp_peer",
                {"IP": TOOLS_IP, "BGP_RIB_OPENCONFIG": "example-bgp-rib"},
            )
