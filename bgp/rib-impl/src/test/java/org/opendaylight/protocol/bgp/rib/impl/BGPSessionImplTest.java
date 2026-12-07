/*
 * Copyright (c) 2014 Cisco Systems, Inc. and others.  All rights reserved.
 *
 * This program and the accompanying materials are made available under the
 * terms of the Eclipse Public License v1.0 which accompanies this distribution,
 * and is available at http://www.eclipse.org/legal/epl-v10.html
 */
package org.opendaylight.protocol.bgp.rib.impl;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertInstanceOf;
import static org.junit.jupiter.api.Assertions.assertNotEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.doNothing;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.spy;
import static org.mockito.Mockito.verify;
import static org.opendaylight.protocol.bgp.rib.impl.CheckUtil.checkIdleState;

import io.netty.buffer.Unpooled;
import io.netty.channel.Channel;
import io.netty.channel.ChannelFuture;
import io.netty.channel.ChannelHandler;
import io.netty.channel.ChannelPipeline;
import io.netty.channel.EventLoop;
import io.netty.util.concurrent.GlobalEventExecutor;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.UnknownHostException;
import java.util.ArrayList;
import java.util.List;
import java.util.ServiceLoader;
import java.util.Set;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.mockito.ArgumentMatchers;
import org.mockito.Mock;
import org.mockito.MockitoAnnotations;
import org.opendaylight.protocol.bgp.parser.BGPDocumentedException;
import org.opendaylight.protocol.bgp.parser.BGPError;
import org.opendaylight.protocol.bgp.parser.BgpExtendedMessageUtil;
import org.opendaylight.protocol.bgp.parser.BgpTableTypeImpl;
import org.opendaylight.protocol.bgp.parser.spi.BGPExtensionConsumerContext;
import org.opendaylight.protocol.bgp.parser.spi.MessageRegistry;
import org.opendaylight.protocol.bgp.parser.spi.PathIdUtil;
import org.opendaylight.protocol.bgp.rib.impl.spi.BGPSessionPreferences;
import org.opendaylight.protocol.bgp.rib.spi.BGPSessionListener;
import org.opendaylight.protocol.bgp.rib.spi.BGPTerminationReason;
import org.opendaylight.protocol.bgp.rib.spi.State;
import org.opendaylight.yang.gen.v1.urn.ietf.params.xml.ns.yang.ietf.inet.types.rev130715.AsNumber;
import org.opendaylight.yang.gen.v1.urn.ietf.params.xml.ns.yang.ietf.inet.types.rev130715.IpAddressNoZone;
import org.opendaylight.yang.gen.v1.urn.ietf.params.xml.ns.yang.ietf.inet.types.rev130715.IpPrefix;
import org.opendaylight.yang.gen.v1.urn.ietf.params.xml.ns.yang.ietf.inet.types.rev130715.Ipv4AddressNoZone;
import org.opendaylight.yang.gen.v1.urn.ietf.params.xml.ns.yang.ietf.inet.types.rev130715.Ipv4Prefix;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.inet.rev180329.ipv4.prefixes.destination.ipv4.Ipv4Prefixes;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.inet.rev180329.update.attributes.mp.reach.nlri.advertized.routes.destination.type.DestinationIpv4Case;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.Notify;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.NotifyBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.Open;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.OpenBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.PathId;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.ProtocolVersion;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.Update;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.UpdateBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.open.message.BgpParameters;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.open.message.BgpParametersBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.open.message.bgp.parameters.OptionalCapabilities;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.open.message.bgp.parameters.OptionalCapabilitiesBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.open.message.bgp.parameters.optional.capabilities.CParametersBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.message.rev200120.open.message.bgp.parameters.optional.capabilities.c.parameters.As4BytesCapabilityBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.AttributesReach;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.BgpTableType;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.CParameters1Builder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.SendReceive;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.mp.capabilities.AddPathCapabilityBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.mp.capabilities.GracefulRestartCapabilityBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.mp.capabilities.MultiprotocolCapabilityBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.mp.capabilities.add.path.capability.AddressFamiliesBuilder;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.rib.rev180329.rib.TablesKey;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.types.rev200120.BgpId;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.types.rev200120.BgpOrigin;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.types.rev200120.Ipv4AddressFamily;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.types.rev200120.UnicastSubsequentAddressFamily;
import org.opendaylight.yangtools.binding.Notification;
import org.opendaylight.yangtools.yang.common.Uint16;
import org.opendaylight.yangtools.yang.common.Uint32;
import org.opendaylight.yangtools.yang.common.Uint8;

class BGPSessionImplTest {
    private static final Uint16 HOLD_TIMER = Uint16.valueOf(3);
    private static final AsNumber AS_NUMBER = new AsNumber(Uint32.valueOf(30));
    private static final Ipv4AddressNoZone BGP_ID = new Ipv4AddressNoZone("1.1.1.2");
    private static final String LOCAL_IP = "1.1.1.4";
    private static final int LOCAL_PORT = 12345;
    private static final Ipv4Prefix PREFIX = new Ipv4Prefix("1.1.1.0/24");
    private static final TablesKey IPV4_TABLE = new TablesKey(Ipv4AddressFamily.VALUE,
        UnicastSubsequentAddressFamily.VALUE);

    @Mock
    private EventLoop eventLoop;

    @Mock
    private Channel speakerListener;

    @Mock
    private ChannelPipeline pipeline;

    private final BgpTableType ipv4tt = new BgpTableTypeImpl(Ipv4AddressFamily.VALUE,
        UnicastSubsequentAddressFamily.VALUE);

    private final List<Notification<?>> receivedMsgs = new ArrayList<>();

    private Open classicOpen;

    private BGPSessionImpl bgpSession;

    private SimpleSessionListener listener;

    @BeforeEach
    void setUp() throws UnknownHostException, Exception {
        try (var mock = MockitoAnnotations.openMocks(this)) {

            final var capa = new ArrayList<OptionalCapabilities>();
            capa.add(new OptionalCapabilitiesBuilder()
                    .setCParameters(new CParametersBuilder()
                        .addAugmentation(new CParameters1Builder()
                            .setMultiprotocolCapability(new MultiprotocolCapabilityBuilder()
                                .setAfi(ipv4tt.getAfi()).setSafi(ipv4tt.getSafi()).build())
                            .setGracefulRestartCapability(new GracefulRestartCapabilityBuilder().build()).build())
                        .setAs4BytesCapability(new As4BytesCapabilityBuilder().setAsNumber(AS_NUMBER).build())
                        .build())
                    .build());
            capa.add(new OptionalCapabilitiesBuilder()
                    .setCParameters(BgpExtendedMessageUtil.EXTENDED_MESSAGE_CAPABILITY)
                .build());

            classicOpen = new OpenBuilder()
                    .setMyAsNumber(Uint16.valueOf(AS_NUMBER.getValue()))
                    .setHoldTimer(HOLD_TIMER)
                    .setVersion(new ProtocolVersion(Uint8.valueOf(4)))
                    .setBgpParameters(List.of(new BgpParametersBuilder().setOptionalCapabilities(capa).build()))
                    .setBgpIdentifier(BGP_ID)
                    .build();

            final ChannelFuture f = mock(ChannelFuture.class);
            doReturn(null).when(f).addListener(any());

            doAnswer(invocation -> {
                BGPSessionImplTest.this.receivedMsgs.add(invocation.getArgument(0, Notification.class));
                return f;
            }).when(speakerListener).writeAndFlush(any(Notification.class));
            doReturn(eventLoop).when(speakerListener).eventLoop();
            doReturn(true).when(speakerListener).isActive();
            doAnswer(invocation -> {
                GlobalEventExecutor.INSTANCE.schedule(invocation.getArgument(0, Runnable.class),
                    invocation.getArgument(1, Long.class), invocation.getArgument(2, TimeUnit.class));
                return null;
            }).when(eventLoop).schedule(any(Runnable.class), any(long.class), any(TimeUnit.class));
            doReturn("TestingChannel").when(speakerListener).toString();
            doReturn(true).when(speakerListener).isWritable();
            doReturn(new InetSocketAddress(InetAddress.getByName(BGP_ID.getValue()), 179)).when(speakerListener)
            .remoteAddress();
            doReturn(new InetSocketAddress(InetAddress.getByName(LOCAL_IP), LOCAL_PORT)).when(speakerListener)
            .localAddress();
            doReturn(pipeline).when(speakerListener).pipeline();
            doReturn(pipeline).when(pipeline).replace(any(ChannelHandler.class), any(String.class),
                any(ChannelHandler.class));
            doReturn(null).when(pipeline).replace(ArgumentMatchers.<Class<ChannelHandler>>any(), any(String.class),
                any(ChannelHandler.class));
            doReturn(pipeline).when(pipeline).addLast(any(ChannelHandler.class));
            final ChannelFuture futureChannel = mock(ChannelFuture.class);
            doReturn(null).when(futureChannel).addListener(any());
            doReturn(futureChannel).when(speakerListener).close();
            listener = new SimpleSessionListener();
            bgpSession = new BGPSessionImpl(listener, speakerListener, classicOpen,
                classicOpen.getHoldTimer().toJava(), null);
            bgpSession.setChannelExtMsgCoder(classicOpen);
        }
    }

    @Test
    void testBGPSession() throws BGPDocumentedException {
        bgpSession.sessionUp();
        assertEquals(State.UP, bgpSession.getState());
        assertEquals(AS_NUMBER, bgpSession.getAsNumber());
        assertEquals(BGP_ID, bgpSession.getBgpId());
        assertEquals(1, bgpSession.getAdvertisedTableTypes().size());
        assertEquals(State.UP, listener.getState());

        bgpSession.handleMessage(new UpdateBuilder().build());
        assertEquals(1, listener.getListMsg().size());
        assertInstanceOf(Update.class, listener.getListMsg().get(0));
        bgpSession.close();
        assertEquals(State.IDLE, bgpSession.getState());
        assertEquals(1, receivedMsgs.size());
        final Notify error = assertInstanceOf(Notify.class, receivedMsgs.get(0));
        assertEquals(BGPError.CEASE.getCode(), error.getErrorCode());
        assertEquals(BGPError.CEASE.getSubcode(), error.getErrorSubcode());
        verify(speakerListener).close();
    }

    @Test
    void testHandleOpenMsg() throws BGPDocumentedException {
        bgpSession.handleMessage(classicOpen);
        assertEquals(State.IDLE, bgpSession.getState());
        assertEquals(1, receivedMsgs.size());
        final Notify error = assertInstanceOf(Notify.class, receivedMsgs.get(0));
        assertEquals(BGPError.FSM_ERROR.getCode(), error.getErrorCode());
        assertEquals(BGPError.FSM_ERROR.getSubcode(), error.getErrorSubcode());
        verify(speakerListener).close();
    }

    @Test
    void testHandleNotifyMsg() throws BGPDocumentedException {
        bgpSession.handleMessage(new NotifyBuilder().setErrorCode(BGPError.BAD_BGP_ID.getCode())
                .setErrorSubcode(BGPError.BAD_BGP_ID.getSubcode()).build());
        assertEquals(State.IDLE, bgpSession.getState());
        verify(speakerListener).close();
    }

    @Test
    void testEndOfInput() throws InterruptedException {
        bgpSession.sessionUp();
        assertEquals(State.UP, listener.getState());
        bgpSession.endOfInput();
        checkIdleState(listener);
    }

    @Test
    void testHoldTimerExpire() throws InterruptedException {
        bgpSession.sessionUp();
        checkIdleState(listener);
        assertEquals(3, receivedMsgs.size());
        final Notify error = assertInstanceOf(Notify.class, receivedMsgs.get(2));
        assertEquals(BGPError.HOLD_TIMER_EXPIRED.getCode(), error.getErrorCode());
        assertEquals(BGPError.HOLD_TIMER_EXPIRED.getSubcode(), error.getErrorSubcode());
        verify(speakerListener).close();
    }

    @Test
    void testSessionRecoveryOnException() throws Exception {
        final BGPSessionListener mockListener = mock(BGPSessionListener.class);
        final IllegalStateException mockedEx = new IllegalStateException("Mocked runtime exception.");

        doThrow(mockedEx).when(mockListener).onSessionUp(any());
        doNothing().when(mockListener).onSessionTerminated(any(), any());
        bgpSession = spy(new BGPSessionImpl(mockListener, speakerListener, classicOpen,
                classicOpen.getHoldTimer().toJava(), null));
        bgpSession.setChannelExtMsgCoder(classicOpen);

        verify(bgpSession, never()).handleException(any());
        verify(bgpSession, never()).writeAndFlush(any(Notification.class));
        verify(bgpSession, never()).terminate(any(BGPDocumentedException.class));
        final var ex = assertThrows(IllegalStateException.class, bgpSession::sessionUp);
        assertSame(mockedEx, ex);
        assertNotEquals(State.UP, bgpSession.getState());
        verify(bgpSession).handleException(any());
        verify(bgpSession).writeAndFlush(any(Notification.class));
        verify(bgpSession).terminate(any(BGPDocumentedException.class));
        verify(mockListener).onSessionTerminated(bgpSession, new BGPTerminationReason(BGPError.CEASE));
    }

    /**
     * The neighbor does not advertise ADD-PATH Send or Both, or ODL does not advertise ADD-PATH Receive or Both, for
     * IPv4 unicast.
     *
     * <p>The neighbor must not send Path Identifiers, so the UPDATE from the neighbor has none (RFC 7911 section 5).
     * The route in that UPDATE must be read as 1.1.1.0/24 without a Path Identifier. The case Both, Send is the one
     * from BGPCEP-705: ODL advertises Send when its add-paths config has receive set to false and send-max set.
     */
    @ParameterizedTest
    @CsvSource({"Both, Send", "Send, Send", "Receive, Send", "Receive, Receive", "Receive, Both"})
    void testWithoutPathId(final SendReceive remoteAddPath, final SendReceive localAddPath) throws Exception {
        // The route has Path Identifier 0, so the serializer writes no Path Identifier
        final var route = decodeRoute(remoteAddPath, localAddPath, PathIdUtil.NON_PATH_ID);
        assertEquals(PREFIX, route.getPrefix());
        assertNull(route.getPathId());
    }

    /**
     * The neighbor advertises ADD-PATH Send or Both and ODL advertises ADD-PATH Receive or Both for IPv4 unicast.
     *
     * <p>ODL receives Path Identifiers, so the UPDATE from the neighbor has one (RFC 7911 section 5). The route in
     * that UPDATE must be read as 1.1.1.0/24 with its Path Identifier.
     */
    @ParameterizedTest
    @CsvSource({"Send, Receive", "Send, Both", "Both, Receive", "Both, Both"})
    void testWithPathId(final SendReceive remoteAddPath, final SendReceive localAddPath) throws Exception {
        final var pathId = new PathId(Uint32.valueOf(5));
        final var route = decodeRoute(remoteAddPath, localAddPath, pathId);
        assertEquals(PREFIX, route.getPrefix());
        assertEquals(pathId, route.getPathId());
    }

    /**
     * The neighbor advertises ADD-PATH Receive or Both and ODL advertises ADD-PATH Send or Both for IPv4 unicast.
     *
     * <p>ODL may send Path Identifiers to the neighbor for IPv4 unicast (RFC 7911 section 5).
     */
    @ParameterizedTest
    @CsvSource({"Receive, Send", "Receive, Both", "Both, Send", "Both, Both"})
    void testSendWithPathId(final SendReceive remoteAddPath, final SendReceive localAddPath) {
        try (var session = createSession(remoteAddPath, localAddPath, new BGPByteToMessageDecoder(loadRegistry()))) {
            assertEquals(Set.of(IPV4_TABLE), session.getAddPathSendTables());
        }
    }

    /**
     * The neighbor advertises ADD-PATH Send or ODL advertises ADD-PATH Receive for IPv4 unicast.
     *
     * <p>ODL must not send Path Identifiers to the neighbor (RFC 7911 section 5). The case Both, Receive is the one
     * where ODL has a global send-max but the neighbor config has only receive set to true.
     */
    @ParameterizedTest
    @CsvSource({"Send, Send", "Send, Receive", "Send, Both", "Receive, Receive", "Both, Receive"})
    void testSendWithoutPathId(final SendReceive remoteAddPath, final SendReceive localAddPath) {
        try (var session = createSession(remoteAddPath, localAddPath, new BGPByteToMessageDecoder(loadRegistry()))) {
            assertEquals(Set.of(), session.getAddPathSendTables());
        }
    }

    /**
     * Sends an UPDATE with the route 1.1.1.0/24 from the neighbor and returns the route ODL decoded from it.
     *
     * @param remoteAddPath the ADD-PATH mode the neighbor advertises for IPv4 unicast
     * @param localAddPath the ADD-PATH mode ODL advertises for IPv4 unicast
     * @param pathId the Path Identifier of the route, 0 to send the route without a Path Identifier
     * @return the decoded route
     */
    private Ipv4Prefixes decodeRoute(final SendReceive remoteAddPath, final SendReceive localAddPath,
            final PathId pathId) throws Exception {
        final var registry = loadRegistry();
        final var decoder = new BGPByteToMessageDecoder(registry);
        // The session is created only to install its add-path setting into the decoder
        try (var unused = createSession(remoteAddPath, localAddPath, decoder)) {
            final var updateBytes = Unpooled.buffer();
            final var mpReach = PeerUtil.createMpReachNlri(new IpAddressNoZone(BGP_ID), List.of(new IpPrefix(PREFIX)),
                pathId);
            registry.serializeMessage(PeerUtil.createUpdate(BgpOrigin.Igp, List.of(), 100, mpReach, null), updateBytes);

            final var decoded = new ArrayList<>();
            decoder.decode(null, updateBytes, decoded);

            assertEquals(1, decoded.size());
            final var update = assertInstanceOf(Update.class, decoded.get(0));
            final var destination = assertInstanceOf(DestinationIpv4Case.class, update.getAttributes()
                .augmentation(AttributesReach.class).getMpReachNlri().getAdvertizedRoutes().getDestinationType());
            final var prefixes = destination.getDestinationIpv4().getIpv4Prefixes();
            assertEquals(1, prefixes.size());
            return prefixes.get(0);
        }
    }

    /**
     * Creates a session where the neighbor and ODL advertise the given ADD-PATH modes for IPv4 unicast.
     *
     * @param remoteAddPath the ADD-PATH mode the neighbor advertises for IPv4 unicast
     * @param localAddPath the ADD-PATH mode ODL advertises for IPv4 unicast
     * @param decoder the decoder the session installs its add-path setting into
     * @return the session
     */
    private BGPSessionImpl createSession(final SendReceive remoteAddPath, final SendReceive localAddPath,
            final BGPByteToMessageDecoder decoder) {
        final var remoteOpen = new OpenBuilder(classicOpen)
            .setBgpParameters(List.of(classicOpen.getBgpParameters().get(0), addPathParameters(remoteAddPath)))
            .build();
        // Hold time 0 so the session does not start its timers
        final var localPreferences = new BGPSessionPreferences(AS_NUMBER, 0, new BgpId(LOCAL_IP), AS_NUMBER,
            List.of(addPathParameters(localAddPath)));
        doReturn(decoder).when(pipeline).get(BGPByteToMessageDecoder.class);
        return new BGPSessionImpl(listener, speakerListener, remoteOpen, localPreferences, null);
    }

    private static MessageRegistry loadRegistry() {
        return ServiceLoader.load(BGPExtensionConsumerContext.class).findFirst().orElseThrow().getMessageRegistry();
    }

    private BgpParameters addPathParameters(final SendReceive sendReceive) {
        return new BgpParametersBuilder()
            .setOptionalCapabilities(List.of(new OptionalCapabilitiesBuilder()
                .setCParameters(new CParametersBuilder()
                    .addAugmentation(new CParameters1Builder()
                        .setAddPathCapability(new AddPathCapabilityBuilder()
                            .setAddressFamilies(List.of(new AddressFamiliesBuilder()
                                .setAfi(ipv4tt.getAfi())
                                .setSafi(ipv4tt.getSafi())
                                .setSendReceive(sendReceive)
                                .build()))
                            .build())
                        .build())
                    .build())
                .build()))
            .build();
    }
}
