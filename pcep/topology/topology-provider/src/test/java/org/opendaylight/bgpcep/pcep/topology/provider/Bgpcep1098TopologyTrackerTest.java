/*
 * Copyright (c) 2026 PANTHEON.tech, s.r.o. and others.  All rights reserved.
 *
 * This program and the accompanying materials are made available under the
 * terms of the Eclipse Public License v1.0 which accompanies this distribution,
 * and is available at http://www.eclipse.org/legal/epl-v10.html
 */
package org.opendaylight.bgpcep.pcep.topology.provider;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.doNothing;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.opendaylight.bgpcep.pcep.server.PceServerProvider;
import org.opendaylight.bgpcep.programming.spi.InstructionScheduler;
import org.opendaylight.bgpcep.programming.spi.InstructionSchedulerFactory;
import org.opendaylight.mdsal.binding.api.DataBroker;
import org.opendaylight.mdsal.binding.api.DataObjectModification;
import org.opendaylight.mdsal.binding.api.DataTreeChangeListener;
import org.opendaylight.mdsal.binding.api.DataTreeModification;
import org.opendaylight.mdsal.binding.api.RpcProviderService;
import org.opendaylight.mdsal.common.api.LogicalDatastoreType;
import org.opendaylight.mdsal.singleton.api.ClusterSingletonService;
import org.opendaylight.mdsal.singleton.api.ClusterSingletonServiceProvider;
import org.opendaylight.protocol.pcep.MessageRegistry;
import org.opendaylight.protocol.pcep.PCEPDispatcher;
import org.opendaylight.protocol.pcep.spi.PCEPExtensionConsumerContext;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.pcep.topology.stats.rpc.rev190321.GetStats;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.topology.pcep.rev250328.TopologyTypes1;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.topology.pcep.rev250328.network.topology.topology.topology.types.TopologyPcep;
import org.opendaylight.yang.gen.v1.urn.tbd.params.xml.ns.yang.network.topology.rev131021.NetworkTopology;
import org.opendaylight.yang.gen.v1.urn.tbd.params.xml.ns.yang.network.topology.rev131021.TopologyId;
import org.opendaylight.yang.gen.v1.urn.tbd.params.xml.ns.yang.network.topology.rev131021.network.topology.Topology;
import org.opendaylight.yang.gen.v1.urn.tbd.params.xml.ns.yang.network.topology.rev131021.network.topology.TopologyKey;
import org.opendaylight.yang.gen.v1.urn.tbd.params.xml.ns.yang.network.topology.rev131021.network.topology.topology.TopologyTypes;
import org.opendaylight.yangtools.binding.DataObjectIdentifier;
import org.opendaylight.yangtools.binding.DataObjectReference;
import org.opendaylight.yangtools.concepts.Registration;

/**
 * BGPCEP-1098 tests to prove {@link PCEPTopologyTracker}'s ability to handle notification over its full lifecycle.
 *
 * <p>We have to verify that very first datastore notification is processed just right when listener is registered and
 * that the datastore notification coming after instance is closed is being skipped.
 */
@ExtendWith(MockitoExtension.class)
@Timeout(10)
class Bgpcep1098TopologyTrackerTest {
    private static final String TOPOLOGY_ID = "pcep-topology";
    private static final TopologyKey TOPOLOGY_KEY = new TopologyKey(new TopologyId(TOPOLOGY_ID));
    private static final DataObjectIdentifier<TopologyPcep> TOPOLOGY_PCEP_ID =
        DataObjectIdentifier.builder(NetworkTopology.class)
            .child(Topology.class, TOPOLOGY_KEY)
            .child(TopologyTypes.class)
            .augmentation(TopologyTypes1.class)
            .child(TopologyPcep.class)
            .build();
    private static final DataObjectIdentifier<Topology> TOPOLOGY_INSTANCE_ID =
        DataObjectIdentifier.builder(NetworkTopology.class).child(Topology.class, TOPOLOGY_KEY).build();

    private enum Delivery {
        /**
         * The initial notification is not delivered, the test drives the listener by itself.
         */
        NONE,
        /**
         * The initial notification is delivered synchronously on the registering thread.
         */
        ON_REGISTERING_THREAD,
        /**
         * The initial notification is delivered from another thread before the registration returns.
         */
        BEFORE_REGISTRATION_RETURNS
    }

    @Mock
    private DataBroker dataBroker;
    @Mock
    private ClusterSingletonServiceProvider singletonService;
    @Mock
    private RpcProviderService rpcProviderService;
    @Mock
    private PCEPExtensionConsumerContext extensions;
    @Mock
    private PCEPDispatcher dispatcher;
    @Mock
    private InstructionSchedulerFactory instructionSchedulerFactory;
    @Mock
    private PceServerProvider pceServerProvider;
    @Mock
    private Registration statsListenerReg;
    @Mock
    private Registration statsRpcReg;
    @Mock
    private InstructionScheduler scheduler;
    @Mock
    private Registration singletonReg;
    @Mock
    private MessageRegistry messageRegistry;
    @Mock
    private Registration noopRegistration;

    private PCEPTopologyTracker tracker;
    private Delivery delivery;
    private DataTreeChangeListener<TopologyPcep> topologyListener;

    @BeforeEach
    void setUp() {
        doReturn(messageRegistry).when(extensions).getMessageHandlerRegistry();
        doNothing().when(noopRegistration).close();
        doNothing().when(statsListenerReg).close();
        doNothing().when(statsRpcReg).close();

        // Registrations made by the tracker constructor: the stats listener in OPERATIONAL, the topology listener in
        // CONFIGURATION
        doAnswer(inv -> {
            if (inv.getArgument(0) == LogicalDatastoreType.CONFIGURATION) {
                return registerTopologyListener(inv.getArgument(2));
            }
            return statsListenerReg;
        }).when(dataBroker).registerTreeChangeListener(any(LogicalDatastoreType.class),
            any(DataObjectReference.class), any());
        doReturn(statsRpcReg).when(rpcProviderService).registerRpcImplementation(any(GetStats.class));
    }

    @AfterEach
    void tearDown() {
        if (tracker != null) {
            tracker.close();
        }
    }

    /**
     * Reproducer for the PCEP topology instance not being created on startup.
     *
     * <p>The distributed datastore registers a listener asynchronously and delivers the initial data on a
     * notification thread, which may happen before {@code registerTreeChangeListener()} returns. That initial
     * notification must result in the topology instance being created.
     */
    @Test
    void testInitialNotificationDeliveredBeforeRegistrationReturns() {
        stubTopologySingleton();
        doReturn(singletonReg).when(singletonService).registerClusterSingletonService(
            any(ClusterSingletonService.class));
        doNothing().when(singletonReg).close();

        delivery = Delivery.BEFORE_REGISTRATION_RETURNS;
        tracker = newTracker();

        verify(instructionSchedulerFactory).createInstructionScheduler(TOPOLOGY_ID);
        verify(singletonService).registerClusterSingletonService(any(ClusterSingletonService.class));
    }

    /**
     * Synchronous version of {@link #testInitialNotificationDeliveredBeforeRegistrationReturns()}.
     */
    @Test
    void testInitialNotificationDeliveredOnRegisteringThread() {
        stubTopologySingleton();
        doReturn(singletonReg).when(singletonService).registerClusterSingletonService(
            any(ClusterSingletonService.class));
        doNothing().when(singletonReg).close();

        delivery = Delivery.ON_REGISTERING_THREAD;
        tracker = newTracker();

        verify(instructionSchedulerFactory).createInstructionScheduler(TOPOLOGY_ID);
        verify(singletonService).registerClusterSingletonService(any(ClusterSingletonService.class));
    }

    /**
     * Notifications delivered after the tracker has been closed must not create any topology instance.
     */
    @Test
    void testNotificationAfterCloseIsIgnored() {
        delivery = Delivery.NONE;
        tracker = newTracker();
        tracker.close();

        // The modification is not stubbed: a closed tracker must not even look at it
        final DataTreeModification<TopologyPcep> modification = mock();
        topologyListener.onDataTreeChanged(List.of(modification));
        verifyNoInteractions(modification);
        verifyNoInteractions(instructionSchedulerFactory, singletonService);
    }

    /**
     * Reproducer for the PCEP topology instance not being instantiated on startup.
     *
     * <p>The cluster singleton service provider instantiates a service synchronously from
     * {@code registerClusterSingletonService()} when the service group is already owned, which happens when the
     * instruction scheduler sharing that group has already been granted ownership. That instantiation must result in
     * the topology instance being created.
     */
    @Test
    void testSingletonInstantiatedBeforeRegistrationReturns() {
        stubTopologySingleton();
        doAnswer(inv -> {
            final var service = inv.getArgument(0, ClusterSingletonService.class);
            service.instantiateServiceInstance();
            final var reg = mock(Registration.class);
            doAnswer(closeInv -> service.closeServiceInstance()).when(reg).close();
            return reg;
        }).when(singletonService).registerClusterSingletonService(any(ClusterSingletonService.class));
        doReturn(noopRegistration).when(dataBroker).registerDataListener(
            eq(LogicalDatastoreType.CONFIGURATION), eq(TOPOLOGY_INSTANCE_ID), any());

        delivery = Delivery.ON_REGISTERING_THREAD;
        tracker = newTracker();

        // PCEPTopologyInstance subscribes to its topology configuration when it is created
        verify(dataBroker).registerDataListener(eq(LogicalDatastoreType.CONFIGURATION), eq(TOPOLOGY_INSTANCE_ID),
            any());
    }

    /**
     * Stub the instruction scheduler backing the topology singleton created for each configured PCEP topology.
     */
    private void stubTopologySingleton() {
        doReturn(scheduler).when(instructionSchedulerFactory).createInstructionScheduler(TOPOLOGY_ID);
        doNothing().when(scheduler).close();
    }

    private PCEPTopologyTracker newTracker() {
        return new PCEPTopologyTracker(dataBroker, singletonService, rpcProviderService, extensions, dispatcher,
            instructionSchedulerFactory, pceServerProvider);
    }

    private Registration registerTopologyListener(final DataTreeChangeListener<TopologyPcep> listener) {
        topologyListener = listener;
        switch (delivery) {
            case null -> throw new NullPointerException();
            case NONE -> {
                // No notification is delivered during registration
            }
            case ON_REGISTERING_THREAD -> listener.onDataTreeChanged(List.of(initialModification()));
            case BEFORE_REGISTRATION_RETURNS ->
                // Deliver the initial notification from another thread, as the datastore does, and wait for it to
                // complete before the registration is handed back to the caller
                CompletableFuture.runAsync(() -> listener.onDataTreeChanged(List.of(initialModification())))
                    .orTimeout(5, TimeUnit.SECONDS)
                    .join();
        }
        return noopRegistration;
    }

    private static DataTreeModification<TopologyPcep> initialModification() {
        // A newly-written topology, i.e. one without data before
        final DataObjectModification<TopologyPcep> rootNode = mock();
        doReturn(DataObjectModification.ModificationType.WRITE).when(rootNode).modificationType();
        doReturn(null).when(rootNode).dataBefore();
        final DataTreeModification<TopologyPcep> modification = mock();
        doReturn(TOPOLOGY_PCEP_ID).when(modification).path();
        doReturn(rootNode).when(modification).getRootNode();
        return modification;
    }
}
