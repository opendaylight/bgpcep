/*
 * Copyright (c) 2014 Cisco Systems, Inc. and others.  All rights reserved.
 *
 * This program and the accompanying materials are made available under the
 * terms of the Eclipse Public License v1.0 which accompanies this distribution,
 * and is available at http://www.eclipse.org/legal/epl-v10.html
 */
package org.opendaylight.protocol.bgp.rib.impl;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.fail;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.doCallRealMethod;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.mock;

import io.netty.channel.Channel;
import io.netty.channel.ChannelHandler;
import io.netty.channel.ChannelPipeline;
import io.netty.channel.DefaultChannelPromise;
import io.netty.channel.EventLoop;
import java.net.InetSocketAddress;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.ServiceLoader;
import java.util.concurrent.TimeUnit;
import org.junit.Before;
import org.junit.Test;
import org.mockito.Mock;
import org.opendaylight.mdsal.common.api.LogicalDatastoreType;
import org.opendaylight.protocol.bgp.parser.BGPDocumentedException;
import org.opendaylight.protocol.bgp.parser.BGPError;
import org.opendaylight.protocol.bgp.parser.impl.message.update.LocalPreferenceAttributeParser;
import org.opendaylight.protocol.bgp.parser.spi.BGPExtensionConsumerContext;
import org.opendaylight.protocol.bgp.rib.impl.spi.BGPSessionPreferences;
import org.opendaylight.protocol.bgp.rib.spi.RIBQNames;
import org.opendaylight.yang.gen.v1.urn.ietf.params.xml.ns.yang.ietf.inet.types.rev130715.IpAddressNoZone;
import org.opendaylight.yang.gen.v1.urn.ietf.params.xml.ns.yang.ietf.inet.types.rev130715.Ipv4AddressNoZone;
import org.opendaylight.yang.gen.v1.urn.ietf.params.xml.ns.yang.ietf.inet.types.rev130715.Ipv4Prefix;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.inet.rev180329.ipv4.routes.ipv4.routes.Ipv4Route;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.KeepaliveBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.Open;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.OpenBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.UpdateBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.open.message.BgpParameters;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.open.message.BgpParametersBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.open.message.bgp.parameters.OptionalCapabilitiesBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.open.message.bgp.parameters.optional.capabilities.CParametersBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.path.attributes.AttributesBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.path.attributes.attributes.AsPath;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.path.attributes.attributes.AsPathBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.path.attributes.attributes.LocalPref;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.path.attributes.attributes.LocalPrefBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.path.attributes.attributes.Origin;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.path.attributes.attributes.OriginBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.update.message.NlriBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.update.message.WithdrawnRoutesBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.AttributesUnreachBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.CParameters1Builder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.RouteRefreshBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.SendReceive;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.attributes.unreach.MpUnreachNlriBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.mp.capabilities.AddPathCapabilityBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.mp.capabilities.MultiprotocolCapabilityBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.mp.capabilities.add.path.capability.AddressFamiliesBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.rib.rev180329.ApplicationRibId;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.rib.rev180329.PeerRole;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.rib.rev180329.bgp.rib.rib.LocRib;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.rib.rev180329.rib.Tables;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.rib.rev180329.rib.TablesKey;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.types.rev200120.BgpId;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.types.rev200120.BgpOrigin;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.types.rev200120.Ipv4AddressFamily;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.types.rev200120.Ipv6AddressFamily;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.types.rev200120.UnicastSubsequentAddressFamily;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.types.rev200120.next.hop.CNextHop;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.types.rev200120.next.hop.c.next.hop.Ipv4NextHopCaseBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.types.rev200120.next.hop.c.next.hop.ipv4.next.hop._case.Ipv4NextHopBuilder;
import org.opendaylight.yangtools.binding.Notification;
import org.opendaylight.yangtools.yang.common.Uint16;
import org.opendaylight.yangtools.yang.common.Uint32;
import org.opendaylight.yangtools.yang.data.api.YangInstanceIdentifier;
import org.opendaylight.yangtools.yang.data.api.YangInstanceIdentifier.NodeIdentifierWithPredicates;
import org.opendaylight.yangtools.yang.data.api.schema.NormalizedNode;
import org.opendaylight.yangtools.yang.data.tree.api.ModificationType;

// FIXME: Migrate to JUnit5 when MDSAL is migrated or rework the test
public class PeerTest extends AbstractRIBTestSetup {
    private static final TablesKey IPV4_TABLE = new TablesKey(Ipv4AddressFamily.VALUE,
        UnicastSubsequentAddressFamily.VALUE);

    @Mock
    private Channel addPathChannel;
    @Mock
    private ChannelPipeline addPathPipeline;

    private final IpAddressNoZone neighborAddress = new IpAddressNoZone(new Ipv4AddressNoZone("127.0.0.1"));
    private ApplicationPeer peer;
    private BGPSessionImpl session;
    private Map<YangInstanceIdentifier, NormalizedNode> routes;
    private BGPPeer classic;

    @Override
    @Before
    public void setUp() throws Exception {
        super.setUp();
        routes = new HashMap<>();
        overrideMockedBehaviour();
    }

    private void overrideMockedBehaviour() {
        doAnswer(invocation -> {
            final var node = invocation.getArgument(2, NormalizedNode.class);
            final var nodeType = node.name().getNodeType();
            if (nodeType.equals(Ipv4Route.QNAME) || nodeType.equals(PREFIX_QNAME)) {
                routes.put(invocation.getArgument(1), node);
            }
            return null;
        }).when(getTransaction()).put(eq(LogicalDatastoreType.OPERATIONAL),
                any(YangInstanceIdentifier.class), any(NormalizedNode.class));

        doAnswer(invocation -> {
            routes.remove(invocation.getArgument(1));
            return null;
        }).when(getTransaction()).delete(eq(LogicalDatastoreType.OPERATIONAL), any(YangInstanceIdentifier.class));
    }

    @Test
    public void testAppPeer() {
        final Ipv4Prefix first = new Ipv4Prefix("127.0.0.2/32");
        final Ipv4Prefix second = new Ipv4Prefix("127.0.0.1/32");
        final Ipv4Prefix third = new Ipv4Prefix("127.0.0.3/32");
        peer = new ApplicationPeer(tableRegistry,
                new ApplicationRibId(neighborAddress.getIpv4AddressNoZone().getValue()),
                neighborAddress.getIpv4AddressNoZone(), getRib());
        peer.instantiateServiceInstance(null, null);
        final YangInstanceIdentifier base = getRib().getYangRibId().node(LocRib.QNAME)
                .node(Tables.QNAME).node(NodeIdentifierWithPredicates.of(Tables.QNAME, Map.of(
                    RIBQNames.AFI_QNAME, Ipv4AddressFamily.QNAME,
                    RIBQNames.SAFI_QNAME, UnicastSubsequentAddressFamily.QNAME)));
        peer.onDataTreeChanged(ipv4Input(base, ModificationType.WRITE, first, second, third));
        assertEquals(3, routes.size());

        peer.onDataTreeChanged(ipv4Input(base, ModificationType.DELETE, third));
        assertEquals(2, routes.size());
    }

    @Test
    public void testClassicPeer() throws Exception {
        classic = AbstractAddPathTest.configurePeer(tableRegistry,
            neighborAddress.getIpv4AddressNoZone(), getRib(), null, PeerRole.Ibgp, new StrictBGPPeerRegistry());
        classic.instantiateServiceInstance();
        mockSession();
        assertEquals(neighborAddress.getIpv4AddressNoZone().getValue(), classic.getName());
        classic.onSessionUp(session);
        assertEquals("""
            BGPPeer{name=127.0.0.1, tables=[TablesKey{afi=Ipv4AddressFamily{qname=\
            (urn:opendaylight:params:xml:ns:yang:bgp-types?revision=2020-01-20)ipv4-address-family}, \
            safi=UnicastSubsequentAddressFamily{qname=\
            (urn:opendaylight:params:xml:ns:yang:bgp-types?revision=2020-01-20)unicast-subsequent-address-family}}]}""",
            classic.toString());

        final UpdateBuilder ub = new UpdateBuilder()
            .setNlri(List.of(
                new NlriBuilder().setPrefix(new Ipv4Prefix("8.0.1.0/28")).build(),
                new NlriBuilder().setPrefix(new Ipv4Prefix("127.0.0.1/32")).build(),
                new NlriBuilder().setPrefix(new Ipv4Prefix("2.2.2.2/24")).build()));
        final Origin origin = new OriginBuilder().setValue(BgpOrigin.Igp).build();
        final AsPath asPath = new AsPathBuilder().setSegments(List.of()).build();
        final CNextHop nextHop = new Ipv4NextHopCaseBuilder().setIpv4NextHop(new Ipv4NextHopBuilder()
                .setGlobal(new Ipv4AddressNoZone("127.0.0.1")).build()).build();
        final AttributesBuilder ab = new AttributesBuilder();
        ub.setAttributes(ab.setOrigin(origin).setAsPath(asPath).setCNextHop(nextHop).build());
        try {
            classic.onMessage(session, ub.build());
            fail();
        } catch (final BGPDocumentedException e) {
            assertEquals(BGPError.MANDATORY_ATTR_MISSING_MSG + "LOCAL_PREF", e.getMessage());
            assertEquals(BGPError.WELL_KNOWN_ATTR_MISSING.getCode(), e.getError().getCode());
            assertEquals(BGPError.WELL_KNOWN_ATTR_MISSING.getSubcode(), e.getError().getSubcode());
            assertArrayEquals(new byte[]{LocalPreferenceAttributeParser.TYPE}, e.getData());
        }
        assertEquals(0, routes.size());

        final LocalPref localPref = new LocalPrefBuilder().setPref(Uint32.valueOf(100)).build();
        ub.setAttributes(ab.setLocalPref(localPref).build());
        classic.onMessage(session, ub.build());
        assertEquals(3, routes.size());

        //create new peer so that it gets advertized routes from RIB
        final BGPPeer testingPeer = AbstractAddPathTest.configurePeer(tableRegistry,
            neighborAddress.getIpv4AddressNoZone(), getRib(), null, PeerRole.Ibgp, new StrictBGPPeerRegistry());
        testingPeer.instantiateServiceInstance();
        testingPeer.onSessionUp(session);
        assertEquals(3, routes.size());

        ub.setNlri(List.of(
            new NlriBuilder().setPrefix(new Ipv4Prefix("8.0.1.0/28")).build(),
            new NlriBuilder().setPrefix(new Ipv4Prefix("8.0.1.16/28")).build()));
        ub.setWithdrawnRoutes(List.of(
            new WithdrawnRoutesBuilder().setPrefix(new Ipv4Prefix("8.0.1.0/28")).build(),
            new WithdrawnRoutesBuilder().setPrefix(new Ipv4Prefix("127.0.0.1/32")).build(),
            new WithdrawnRoutesBuilder().setPrefix(new Ipv4Prefix("2.2.2.2/24")).build()));
        classic.onMessage(session, ub.build());
        assertEquals(2, routes.size());
        classic.onMessage(session, new KeepaliveBuilder().build());
        classic.onMessage(session, new UpdateBuilder()
            .setAttributes(new AttributesBuilder()
                .addAugmentation(new AttributesUnreachBuilder()
                    .setMpUnreachNlri(new MpUnreachNlriBuilder()
                        .setAfi(Ipv4AddressFamily.VALUE)
                        .setSafi(UnicastSubsequentAddressFamily.VALUE)
                        .build())
                    .build())
                .build())
            .build());
        classic.onMessage(session, new RouteRefreshBuilder()
            .setAfi(Ipv4AddressFamily.VALUE)
            .setSafi(UnicastSubsequentAddressFamily.VALUE)
            .build());
        classic.onMessage(session, new RouteRefreshBuilder()
                .setAfi(Ipv6AddressFamily.VALUE)
                .setSafi(UnicastSubsequentAddressFamily.VALUE).build());
        assertEquals(2, routes.size());
        classic.releaseConnection();
    }

    /**
     * The neighbor advertises ADD-PATH Both and ODL advertises ADD-PATH Receive for IPv4 unicast.
     *
     * <p>ODL must not send Path Identifiers to the neighbor (RFC 7911 section 5). This is the case where ODL has a
     * global send-max but the neighbor config has only receive set to true.
     */
    @Test
    public void testSendWithoutPathId() {
        final var testingPeer = AbstractAddPathTest.configurePeer(tableRegistry,
            neighborAddress.getIpv4AddressNoZone(), getRib(), null, PeerRole.Ibgp, new StrictBGPPeerRegistry());
        final var decoder = new BGPByteToMessageDecoder(ServiceLoader.load(BGPExtensionConsumerContext.class)
            .findFirst().orElseThrow().getMessageRegistry());
        doReturn(addPathPipeline).when(addPathChannel).pipeline();
        doReturn(addPathPipeline).when(addPathPipeline).addLast(any(ChannelHandler.class));
        doReturn(decoder).when(addPathPipeline).get(BGPByteToMessageDecoder.class);
        doReturn(Boolean.TRUE).when(addPathChannel).isWritable();
        // The promise never completes, so listeners the session adds to it never run
        final var promise = new DefaultChannelPromise(addPathChannel);
        doReturn(promise).when(addPathChannel).writeAndFlush(any(Notification.class));
        doReturn(promise).when(addPathChannel).close();
        doCallRealMethod().when(addPathChannel).toString();
        doReturn(new InetSocketAddress("localhost", 12345)).when(addPathChannel).remoteAddress();
        doReturn(new InetSocketAddress("localhost", 12345)).when(addPathChannel).localAddress();

        final var remoteOpen = new OpenBuilder()
            .setBgpIdentifier(new Ipv4AddressNoZone("1.1.1.1"))
            .setHoldTimer(Uint16.valueOf(50))
            .setMyAsNumber(Uint16.valueOf(72))
            .setBgpParameters(List.of(new BgpParametersBuilder()
                .setOptionalCapabilities(List.of(new OptionalCapabilitiesBuilder()
                    .setCParameters(new CParametersBuilder()
                        .addAugmentation(new CParameters1Builder()
                            .setMultiprotocolCapability(new MultiprotocolCapabilityBuilder()
                                .setAfi(Ipv4AddressFamily.VALUE)
                                .setSafi(UnicastSubsequentAddressFamily.VALUE)
                                .build())
                            .build())
                        .build())
                    .build()))
                .build(), addPathParameters(SendReceive.Both)))
            .build();
        // Hold time 0 so the session does not start its timers
        final var localPreferences = new BGPSessionPreferences(AbstractAddPathTest.AS_NUMBER, 0,
            new BgpId(AbstractAddPathTest.RIB_ID), AbstractAddPathTest.AS_NUMBER,
            List.of(addPathParameters(SendReceive.Receive)));
        testingPeer.onSessionUp(new BGPSessionImpl(testingPeer, addPathChannel, remoteOpen, localPreferences, null));
        try {
            assertFalse("ODL advertised ADD-PATH Receive, so it must not send Path Identifiers to the neighbor",
                testingPeer.supportsAddPathSupported(IPV4_TABLE));
        } finally {
            testingPeer.releaseConnection();
        }
    }

    private static BgpParameters addPathParameters(final SendReceive sendReceive) {
        return new BgpParametersBuilder()
            .setOptionalCapabilities(List.of(new OptionalCapabilitiesBuilder()
                .setCParameters(new CParametersBuilder()
                    .addAugmentation(new CParameters1Builder()
                        .setAddPathCapability(new AddPathCapabilityBuilder()
                            .setAddressFamilies(List.of(new AddressFamiliesBuilder()
                                .setAfi(Ipv4AddressFamily.VALUE)
                                .setSafi(UnicastSubsequentAddressFamily.VALUE)
                                .setSendReceive(sendReceive)
                                .build()))
                            .build())
                        .build())
                    .build())
                .build()))
            .build();
    }

    private void mockSession() {
        final EventLoop eventLoop = mock(EventLoop.class);
        final Channel channel = mock(Channel.class);
        final ChannelPipeline pipeline = mock(ChannelPipeline.class);
        doReturn(null).when(eventLoop).schedule(any(Runnable.class), any(long.class), any(TimeUnit.class));
        doReturn(eventLoop).when(channel).eventLoop();
        doReturn(Boolean.TRUE).when(channel).isWritable();
        doReturn(null).when(channel).close();
        doReturn(pipeline).when(channel).pipeline();
        doCallRealMethod().when(channel).toString();
        doReturn(pipeline).when(pipeline).addLast(any(ChannelHandler.class));
        doReturn(new DefaultChannelPromise(channel)).when(channel).writeAndFlush(any(Notification.class));
        doReturn(new InetSocketAddress("localhost", 12345)).when(channel).remoteAddress();
        doReturn(new InetSocketAddress("localhost", 12345)).when(channel).localAddress();
        final List<BgpParameters> params = List.of(new BgpParametersBuilder()
            .setOptionalCapabilities(List.of(new OptionalCapabilitiesBuilder()
                .setCParameters(new CParametersBuilder()
                    .addAugmentation(new CParameters1Builder()
                        .setMultiprotocolCapability(new MultiprotocolCapabilityBuilder()
                            .setAfi(Ipv4AddressFamily.VALUE)
                            .setSafi(UnicastSubsequentAddressFamily.VALUE)
                            .build())
                        .build())
                    .build())
                .build()))
            .build());
        final Open openObj = new OpenBuilder()
                .setBgpIdentifier(new Ipv4AddressNoZone("1.1.1.1"))
                .setHoldTimer(Uint16.valueOf(50))
                .setMyAsNumber(Uint16.valueOf(72))
                .setBgpParameters(params).build();
        session = new BGPSessionImpl(classic, channel, openObj, 30, null);
        session.setChannelExtMsgCoder(openObj);
    }
}
