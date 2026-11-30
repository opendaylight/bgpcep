/*
 * Copyright (c) 2018 AT&T Intellectual Property. All rights reserved.
 *
 * This program and the accompanying materials are made available under the
 * terms of the Eclipse Public License v1.0 which accompanies this distribution,
 * and is available at http://www.eclipse.org/legal/epl-v10.html
 */
package org.opendaylight.protocol.bgp.rib.impl;

import static com.google.common.base.Verify.verifyNotNull;
import static java.util.Objects.requireNonNull;
import static org.opendaylight.protocol.bgp.rib.spi.RIBNodeIdentifiers.ADJRIBOUT_NID;
import static org.opendaylight.protocol.bgp.rib.spi.RIBNodeIdentifiers.ATTRIBUTES_NID;
import static org.opendaylight.protocol.bgp.rib.spi.RIBNodeIdentifiers.PEER_NID;
import static org.opendaylight.protocol.bgp.rib.spi.RIBNodeIdentifiers.TABLES_NID;
import static org.opendaylight.protocol.bgp.rib.spi.RIBNodeIdentifiers.UPTODATE_NID;

import com.google.common.annotations.VisibleForTesting;
import com.google.common.util.concurrent.FluentFuture;
import com.google.common.util.concurrent.FutureCallback;
import com.google.common.util.concurrent.MoreExecutors;
import com.google.errorprone.annotations.concurrent.GuardedBy;
import edu.umd.cs.findbugs.annotations.SuppressFBWarnings;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import org.eclipse.jdt.annotation.NonNull;
import org.eclipse.jdt.annotation.NonNullByDefault;
import org.eclipse.jdt.annotation.Nullable;
import org.opendaylight.mdsal.common.api.CommitInfo;
import org.opendaylight.mdsal.common.api.LogicalDatastoreType;
import org.opendaylight.mdsal.dom.api.DOMDataTreeWriteOperations;
import org.opendaylight.mdsal.dom.api.DOMTransactionChain;
import org.opendaylight.protocol.bgp.rib.impl.spi.RIB;
import org.opendaylight.protocol.bgp.rib.impl.spi.RIBSupportContext;
import org.opendaylight.protocol.bgp.rib.impl.state.BGPPeerStateImpl;
import org.opendaylight.protocol.bgp.rib.spi.BGPSession;
import org.opendaylight.protocol.bgp.rib.spi.IdentifierUtils;
import org.opendaylight.protocol.bgp.rib.spi.RIBNormalizedNodes;
import org.opendaylight.protocol.bgp.rib.spi.RIBQNames;
import org.opendaylight.protocol.bgp.rib.spi.RIBSupport;
import org.opendaylight.protocol.bgp.rib.spi.entry.AbstractAdvertizedRoute;
import org.opendaylight.protocol.bgp.rib.spi.entry.ActualBestPathRoutes;
import org.opendaylight.protocol.bgp.rib.spi.entry.AdvertizedRoute;
import org.opendaylight.protocol.bgp.rib.spi.entry.RouteEntryDependenciesContainer;
import org.opendaylight.protocol.bgp.rib.spi.entry.RouteKeyIdentifier;
import org.opendaylight.protocol.bgp.rib.spi.entry.StaleBestPathRoute;
import org.opendaylight.protocol.bgp.rib.spi.policy.BGPRouteEntryImportParameters;
import org.opendaylight.protocol.bgp.rib.spi.state.BGPAfiSafiState;
import org.opendaylight.protocol.bgp.rib.spi.state.BGPErrorHandlingState;
import org.opendaylight.protocol.bgp.rib.spi.state.BGPPeerState;
import org.opendaylight.protocol.bgp.rib.spi.state.BGPPeerStateProvider;
import org.opendaylight.yang.gen.v1.urn.ietf.params.xml.ns.yang.ietf.inet.types.rev130715.AsNumber;
import org.opendaylight.yang.gen.v1.urn.ietf.params.xml.ns.yang.ietf.inet.types.rev130715.IpAddressNoZone;
import org.opendaylight.yang.gen.v1.urn.ietf.params.xml.ns.yang.ietf.routing.types.rev171204.Uint24;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.multiprotocol.rev180329.SendReceive;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.rib.rev180329.PeerId;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.rib.rev180329.PeerRole;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.rib.rev180329.bgp.rib.rib.Peer;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.rib.rev180329.bgp.rib.rib.peer.SupportedTables;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.rib.rev180329.rib.TablesKey;
import org.opendaylight.yang.gen.v1.urn.opendaylight.params.xml.ns.yang.bgp.types.rev200120.ClusterIdentifier;
import org.opendaylight.yangtools.yang.common.Empty;
import org.opendaylight.yangtools.yang.common.QName;
import org.opendaylight.yangtools.yang.data.api.YangInstanceIdentifier;
import org.opendaylight.yangtools.yang.data.api.YangInstanceIdentifier.NodeIdentifier;
import org.opendaylight.yangtools.yang.data.api.YangInstanceIdentifier.NodeIdentifierWithPredicates;
import org.opendaylight.yangtools.yang.data.api.schema.ContainerNode;
import org.opendaylight.yangtools.yang.data.api.schema.MapEntryNode;
import org.opendaylight.yangtools.yang.data.spi.node.ImmutableNodes;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

abstract sealed class AbstractPeer extends BGPPeerStateImpl
        implements BGPPeerStateProvider, BGPRouteEntryImportParameters, org.opendaylight.protocol.bgp.rib.spi.Peer,
                   FutureCallback<Empty>
        permits ApplicationPeer, BGPPeer {
    private static final Logger LOG = LoggerFactory.getLogger(AbstractPeer.class);
    private static final @NonNull QName PEER_ROLE_QNAME = QName.create(Peer.QNAME, "peer-role").intern();
    private static final @NonNull NodeIdentifier PEER_ID = NodeIdentifier.create(RIBQNames.PEER_ID_QNAME);
    private static final @NonNull NodeIdentifier PEER_ROLE = NodeIdentifier.create(PEER_ROLE_QNAME);
    private static final @NonNull NodeIdentifier PEER_TABLES = NodeIdentifier.create(SupportedTables.QNAME);
    private static final @NonNull QName SEND_RECEIVE = QName.create(SupportedTables.QNAME, "send-receive").intern();

    final @NonNull RTCClientRouteCache rtCache = new RTCClientRouteCache();
    final @NonNull RIB rib;

    private final ClusterIdentifier clusterId;
    private final @NonNull PeerRole role;
    private final AsNumber localAs;
    private final @NonNull String name;

    // FIXME: Revisit locking here to improve concurrency:
    //        -- identifiers, peerId are a shared resource
    //        -- domChain seems to really be 'ribInChain', accessed from netty thread
    //        -- ribOutChain is accessed from LocRibWriter
    //        hence we want to use the two chains concurrently. The problem is their lifecycle in response to errors,
    //        which needs figuring out.
    @GuardedBy("this")
    private DOMTransactionChain domChain = null;

    // FIXME: these two are invariant once the peer is 'connected' -- which happens instantaneously for ApplicationPeer.
    //        There are also a number YangInstanceIdentifiers which are tied to it. We want to keep all of them in one
    //        structure for isolation. This could be a separate DTO or isolated into an abstract behavior class.
    @GuardedBy("this")
    private PeerId peerId;
    @GuardedBy("this")
    private YangInstanceIdentifier peerPath;
    // FIXME: similar to the two above, but has a distinct lifecycle:
    //        - requires peerId/peerPath
    //        - instantiated on first connection
    //        - retained in graceful restart scenarios
    @GuardedBy("this")
    AdjRibInWriter adjRibInWriter;

    // These seem to be separate
    @GuardedBy("this")
    @VisibleForTesting
    DOMTransactionChain ribOutChain;
    @GuardedBy("this")
    private FluentFuture<? extends CommitInfo> submitted;

    AbstractPeer(
            final RIB rib,
            final String name,
            final String groupId,
            final PeerRole role,
            final @Nullable ClusterIdentifier clusterId,
            final @Nullable AsNumber localAs,
            final IpAddressNoZone neighborAddress,
            final Set<TablesKey> afiSafisAdvertized,
            final Set<TablesKey> afiSafisGracefulAdvertized,
            final Map<TablesKey, Uint24> afiSafisLlGracefulAdvertized) {
        super(rib.getInstanceIdentifier(), groupId, neighborAddress, afiSafisAdvertized, afiSafisGracefulAdvertized,
                afiSafisLlGracefulAdvertized);
        this.rib = rib;
        this.name = requireNonNull(name);
        this.role = requireNonNull(role);
        this.clusterId = clusterId;
        this.localAs = localAs;
    }

    @Override
    public final @NonNull BGPPeerState getPeerState() {
        return this;
    }

    @GuardedBy("this")
    final FluentFuture<? extends CommitInfo> removePeer() {
        // captured for callback
        final var removedPeer = peerId;
        if (removedPeer == null) {
            return CommitInfo.emptyFluentFuture();
        }

        LOG.info("Closed peer {} removed", removedPeer);
        final var tx = domChain.newWriteOnlyTransaction();
        tx.delete(LogicalDatastoreType.OPERATIONAL, peerPath);
        final var future = tx.commit();
        future.addCallback(new FutureCallback<CommitInfo>() {
            @Override
            public void onSuccess(final CommitInfo result) {
                LOG.debug("Peer {} removed", removedPeer);
            }

            @Override
            public void onFailure(final Throwable throwable) {
                LOG.error("Failed to remove peer {}", removedPeer, throwable);
            }
        }, MoreExecutors.directExecutor());
        return future;
    }

    @Override
    public final synchronized PeerId getPeerId() {
        return requirePeerId();
    }

    @GuardedBy("this")
    final PeerId peerId() {
        return peerId;
    }

    @GuardedBy("this")
    @SuppressWarnings("null")
    final @NonNull PeerId requirePeerId() {
        return verifyNotNull(peerId);
    }

    /**
     * Resolve {@link #peerId()} to the specified value. The value is considered to have originated
     * from the equivalent of {@link BGPSession#getBgpId()}.
     *
     * @param newPeerId the {@link #peerId()} to resolve to.
     * @return new value of {@link #peerPath()}
     */
    @GuardedBy("this")
    @NonNullByDefault
    final YangInstanceIdentifier setPeerId(final PeerId newPeerId) {
        peerId = requireNonNull(newPeerId);
        final var ret = rib.getYangRibId().node(PEER_NID).node(IdentifierUtils.domPeerId(newPeerId));
        peerPath = ret;
        return ret;
    }

    @GuardedBy("this")
    @SuppressWarnings("null")
    final @NonNull YangInstanceIdentifier peerPath() {
        return verifyNotNull(peerPath);
    }

    @Override
    public final PeerRole getRole() {
        return role;
    }

    @Override
    public final PeerRole getFromPeerRole() {
        return getRole();
    }

    @Override
    public final PeerId getFromPeerId() {
        return getPeerId();
    }

    @Override
    public final ClusterIdentifier getFromClusterId() {
        return getClusterId();
    }

    @Override
    public final void onSuccess(final Empty value) {
        LOG.debug("Transaction chain successful");
    }

    @Override
    public final BGPErrorHandlingState getBGPErrorHandlingState() {
        return this;
    }

    @Override
    public final BGPAfiSafiState getBGPAfiSafiState() {
        return this;
    }

    @Override
    public final AsNumber getFromPeerLocalAs() {
        return getLocalAs();
    }

    @Override
    public final String getName() {
        return name;
    }

    @Override
    public final ClusterIdentifier getClusterId() {
        return clusterId;
    }

    @Override
    public final AsNumber getLocalAs() {
        return localAs;
    }

    @GuardedBy("this")
    @SuppressFBWarnings(value = "IS2_INCONSISTENT_SYNC", justification = "SpotBugs does not grok @GuardedBy")
    final @Nullable DOMTransactionChain ribInChain() {
        return domChain;
    }

    /**
     * Returns true if route can be send.
     */
    private boolean filterRoutes(final PeerId fromPeer, final TablesKey localTK) {
        return supportsTable(localTK) && !fromPeer.equals(getPeerId());
    }

    /**
     * Creates Table Adj Rib Out Instance identifier.
     *
     * @param tablekey table key
     * @return instance identifier.
     */
    @NonNullByDefault
    abstract YangInstanceIdentifier getRibOutIId(NodeIdentifierWithPredicates tablekey);

    @Override
    public final synchronized void initializeRibOut(final RouteEntryDependenciesContainer entryDep,
            final List<ActualBestPathRoutes> routesToStore) {
        if (ribOutChain == null) {
            LOG.debug("Session closed, skip changes to peer AdjRibsOut {}", peerId);
            return;
        }

        final var ribSupport = entryDep.getRIBSupport();
        final var tableRibout = getRibOutIId(ribSupport.tablesKey());
        final boolean addPathSupported = supportsAddPathSupported(ribSupport.getTablesKey());

        final var tx = ribOutChain.newWriteOnlyTransaction();
        for (var initRoute : routesToStore) {
            if (!supportsLLGR() && initRoute.isDepreferenced()) {
                // Stale Long-lived Graceful Restart routes should not be propagated
                continue;
            }

            final var fromPeerId = initRoute.getFromPeerId();
            if (!filterRoutes(fromPeerId, ribSupport.getTablesKey())) {
                continue;
            }

            final var route = initRoute.getRoute();
            final var fromPeer = entryDep.getPeerTracker().getPeer(fromPeerId);
            if (fromPeer == null) {
                LOG.debug("Failed to acquire peer structure for {}, ignoring route {}", fromPeerId, initRoute);
                continue;
            }

            final var routePath = createRoutePath(ribSupport, tableRibout, initRoute, addPathSupported);
            final var effAttrs = applyExportPolicy(entryDep, fromPeerId, route, routePath, initRoute.getAttributes());
            if (effAttrs != null) {
                storeRoute(ribSupport, initRoute, route, routePath, effAttrs, tx);
            }
        }

        final var future = tx.commit();
        submitted = future;
        future.addCallback(new FutureCallback<CommitInfo>() {
            @Override
            public void onSuccess(final CommitInfo result) {
                LOG.trace("Successful update commit");
            }

            @Override
            public void onFailure(final Throwable trw) {
                LOG.error("Failed update commit", trw);
            }
        }, MoreExecutors.directExecutor());
    }

    @Override
    public final synchronized void refreshRibOut(final RouteEntryDependenciesContainer entryDep,
            final List<StaleBestPathRoute> staleRoutes, final List<AdvertizedRoute> newRoutes) {
        if (ribOutChain == null) {
            LOG.debug("Session closed, skip changes to peer AdjRibsOut {}", peerId);
            return;
        }

        final var peerTracker = entryDep.getPeerTracker();
        final var ribSupport = entryDep.getRIBSupport();
        final var tableRibout = getRibOutIId(ribSupport.tablesKey());
        final var tk = ribSupport.getTablesKey();
        final var addPathSupported = supportsAddPathSupported(tk);

        final var tx = ribOutChain.newWriteOnlyTransaction();

        for (var staleRoute : staleRoutes) {
            removeRoute(ribSupport, addPathSupported, tableRibout, staleRoute, tx);
        }
        for (var newRoute : newRoutes) {
            final var fromPeerId = newRoute.getFromPeerId();
            if (!filterRoutes(fromPeerId, tk) || !newRoute.isFirstBestPath() && !addPathSupported) {
                continue;
            }
            if (!supportsLLGR() && newRoute.isDepreferenced()) {
                // https://tools.ietf.org/html/draft-uttaro-idr-bgp-persistence-04#section-4.3
                //     o  The route SHOULD NOT be advertised to any neighbor from which the
                //        Long-lived Graceful Restart Capability has not been received.  The
                //        exception is described in the Optional Partial Deployment
                //        Procedure section (Section 4.7).  Note that this requirement
                //        implies that such routes should be withdrawn from any such
                //        neighbor.
                deleteRoute(ribSupport, addPathSupported, tableRibout, newRoute, tx);
                continue;
            }

            final var fromPeer = peerTracker.getPeer(fromPeerId);
            final var attributes = newRoute.getAttributes();
            if (fromPeer != null && attributes != null) {
                final var routePath = createRoutePath(ribSupport, tableRibout, newRoute, addPathSupported);
                final var route = newRoute.getRoute();
                final var effAttrs = applyExportPolicy(entryDep, fromPeerId, route, routePath, attributes);
                if (effAttrs != null) {
                    storeRoute(ribSupport, newRoute, route, routePath, effAttrs, tx);
                }
            }
        }

        final var future = tx.commit();
        submitted = future;
        future.addCallback(new FutureCallback<CommitInfo>() {
            @Override
            public void onSuccess(final CommitInfo result) {
                LOG.trace("Successful update commit");
            }

            @Override
            public void onFailure(final Throwable trw) {
                LOG.error("Failed update commit", trw);
            }
        }, MoreExecutors.directExecutor());
    }

    @Override
    public final synchronized void reEvaluateAdvertizement(final RouteEntryDependenciesContainer entryDep,
                final List<ActualBestPathRoutes> routesToStore) {
        if (ribOutChain == null) {
            LOG.debug("Session closed, skip changes to peer AdjRibsOut {}", peerId);
            return;
        }

        final var ribSupport = entryDep.getRIBSupport();
        final var tk = ribSupport.tablesKey();
        final boolean addPathSupported = supportsAddPathSupported(ribSupport.getTablesKey());

        final var tx = ribOutChain.newWriteOnlyTransaction();
        for (var actualBestRoute : routesToStore) {
            final var fromPeerId = actualBestRoute.getFromPeerId();
            if (!filterRoutes(fromPeerId, ribSupport.getTablesKey())) {
                continue;
            }

            final var tableRibout = getRibOutIId(tk);
            // Stale Long-lived Graceful Restart routes should not be propagated
            if (supportsLLGR() || !actualBestRoute.isDepreferenced()) {
                final var routePath = createRoutePath(ribSupport, tableRibout, actualBestRoute, addPathSupported);
                final var route = actualBestRoute.getRoute();
                final var effAttrs = applyExportPolicy(entryDep, fromPeerId, route, routePath,
                    actualBestRoute.getAttributes());
                if (effAttrs != null) {
                    storeRoute(ribSupport, actualBestRoute, route, routePath, effAttrs, tx);
                    continue;
                }
            }

            deleteRoute(ribSupport, addPathSupported, tableRibout, actualBestRoute, tx);
        }

        final var future = tx.commit();
        submitted = future;
        future.addCallback(new FutureCallback<CommitInfo>() {
            @Override
            public void onSuccess(final CommitInfo result) {
                LOG.trace("Successful update commit");
            }

            @Override
            public void onFailure(final Throwable trw) {
                LOG.error("Failed update commit", trw);
            }
        }, MoreExecutors.directExecutor());
    }

    private @Nullable ContainerNode applyExportPolicy(final RouteEntryDependenciesContainer entryDep,
            final PeerId fromPeerId, final MapEntryNode route, final YangInstanceIdentifier routePath,
            final ContainerNode attrs) {
        final var fromPeer = entryDep.getPeerTracker().getPeer(fromPeerId);
        final var ribSupport = entryDep.getRIBSupport();

        final var bindingAttrs = ribSupport.attributeFromContainerNode(attrs);
        final var exportAttrs = entryDep.getRoutingPolicies()
            .applyExportPolicies(new ToPeerExportParameters(fromPeer, this, ribSupport.extractRouteKey(route.name())),
                bindingAttrs, entryDep.getAfiSafType());
        if (exportAttrs == null) {
            // Discards route
            return null;
        }

        // If the same object is returned we can just reuse 'attrs' instead. Since we are in control of lifecycle here,
        // we use identity comparison, as equality is too costly for the common case -- assuming export policy will not
        // churn objects when it does not have to
        return exportAttrs == bindingAttrs ? attrs
            : ribSupport.attributeToContainerNode(routePath.node(ribSupport.routeAttributesIdentifier()), exportAttrs);
    }

    private static YangInstanceIdentifier createRoutePath(final RIBSupport ribSupport,
            final YangInstanceIdentifier tableRibout, final RouteKeyIdentifier advRoute, final boolean withAddPath) {
        return ribSupport.createRouteIdentifier(tableRibout,
            withAddPath ? advRoute.getAddPathRouteKeyIdentifier() : advRoute.getNonAddPathRouteKeyIdentifier());
    }

    @GuardedBy("this")
    private void storeRoute(final RIBSupport ribSupport, final RouteKeyIdentifier advRoute, final MapEntryNode route,
            final YangInstanceIdentifier routePath, final ContainerNode effAttr, final DOMDataTreeWriteOperations tx) {
        LOG.debug("Write advRoute {} to peer AdjRibsOut {}", advRoute, peerId);
        tx.put(LogicalDatastoreType.OPERATIONAL, routePath, ribSupport.createRoute(route,
            (NodeIdentifierWithPredicates) routePath.getLastPathArgument(), effAttr));
    }

    @GuardedBy("this")
    private void removeRoute(final RIBSupport ribSupport, final boolean addPathSupported,
            final YangInstanceIdentifier tableRibout, final StaleBestPathRoute staleRoute,
            final DOMDataTreeWriteOperations tx) {
        if (addPathSupported) {
            for (var id : staleRoute.getAddPathRouteKeyIdentifiers()) {
                final var ribOutTarget = ribSupport.createRouteIdentifier(tableRibout, id);
                LOG.trace("Removing {} from transaction for peer {}", ribOutTarget, peerId);
                tx.delete(LogicalDatastoreType.OPERATIONAL, ribOutTarget);
            }
            return;
        }

        if (!staleRoute.isNonAddPathBestPathNew()) {
            return;
        }

        final var ribOutTarget = ribSupport.createRouteIdentifier(tableRibout,
                staleRoute.getNonAddPathRouteKeyIdentifier());
        LOG.trace("Removing {} from transaction for peer {}", ribOutTarget, peerId);
        tx.delete(LogicalDatastoreType.OPERATIONAL, ribOutTarget);
    }

    // FIXME: why is this different from removeRoute()?
    @GuardedBy("this")
    private void deleteRoute(final RIBSupport ribSupport, final boolean addPathSupported,
            final YangInstanceIdentifier tableRibout, final AbstractAdvertizedRoute advRoute,
            final DOMDataTreeWriteOperations tx) {
        final var ribOutTarget = ribSupport.createRouteIdentifier(tableRibout,
            addPathSupported ? advRoute.getAddPathRouteKeyIdentifier() : advRoute.getNonAddPathRouteKeyIdentifier());
        LOG.trace("Removing {} from transaction for peer {}", ribOutTarget, peerId);
        tx.delete(LogicalDatastoreType.OPERATIONAL, ribOutTarget);
    }

    /**
     * Releases the RIB-out chain. Optionally waits for the submitted future before closing.
     * This wait has to be asynchronous, so it does not block, because a potential
     * {@link BGPPeer#onRibOutChainFailed} callback needs the same lock. Assigns {@code null} to
     * {@code ribOutChain} so no further writes can be issued.
     *
     * @param isWaitForSubmitted if true, wait for submitted future before closing binding chain. if false, don't wait.
     */
    @VisibleForTesting
    final synchronized void releaseRibOutChain(final boolean isWaitForSubmitted) {
        // take ownership of the chain
        final var chain = ribOutChain;
        if (chain == null) {
            return;
        }
        ribOutChain = null;

        // take ownership of the last committed transaction
        final var last = submitted;
        submitted = null;

        // decide whether to close the chain immediately: the isDone() check is a pure optimization
        if (isWaitForSubmitted && last != null && !last.isDone()) {
            LOG.trace("Deferring chain close until after {} is done", last);
            last.addCallback(new FutureCallback<CommitInfo>() {
                @Override
                public void onSuccess(final CommitInfo result) {
                    LOG.trace("Successful submitted before chain close");
                    closeRibOutChain(chain);
                }

                @Override
                public void onFailure(final Throwable throwable) {
                    LOG.error("Write routes failed", throwable);
                }
            }, MoreExecutors.directExecutor());
        } else {
            closeRibOutChain(chain);
        }
    }

    // FIXME: what is the locking contract here?
    private void closeRibOutChain(final DOMTransactionChain chain) {
        LOG.info("Closing peer chain {}", getPeerId());
        chain.close();
    }

    @GuardedBy("this")
    final void activate() {
        setActive(true);
    }

    @GuardedBy("this")
    final @NonNull FluentFuture<? extends @NonNull CommitInfo> initializeDatastore(final Set<TablesKey> tables,
            final Map<TablesKey, SendReceive> addPathTablesType) {
        final var localPeerPath = peerPath();
        final var newPeerId = requirePeerId();
        final var supportRegistry = rib.getRibSupportContext();
        final var adjTables = AdjRibInTables.of(localPeerPath, tables,
            tableType -> {
                final var supportContext = supportRegistry.getRIBSupportContext(tableType);
                if (supportContext == null) {
                    LOG.warn("No support for table type {}, skipping it", tableType);
                }
                return supportContext;
            });

        final var chain = createDomChain();
        final var tx = chain.newWriteOnlyTransaction();
        initializeDatastore(tx, localPeerPath, newPeerId, role, adjTables, addPathTablesType::get);

        final var ret = tx.commit();
        adjRibInWriter = new AdjRibInWriter(chain, adjTables);
        return ret;
    }

    @VisibleForTesting
    static final void initializeDatastore(final DOMDataTreeWriteOperations tx, final YangInstanceIdentifier peerPath,
            final PeerId peerId, final PeerRole role, final AdjRibInTables adjTables,
            final Function<TablesKey, @Nullable SendReceive> sendReceive) {
        final var peerKey = IdentifierUtils.domPeerId(peerId);

        tx.put(LogicalDatastoreType.OPERATIONAL, peerPath, skeletonOf(peerKey, peerId.getValue(), role));
        LOG.debug("New peer {} structure installed.", peerPath);

        adjTables.forEach((tableType, table) -> {
            installAdjRibInTables(tableType, table, tx);
            installAdjRibsOutTables(peerPath, table.ribSupport(), sendReceive.apply(tableType), tx);
        });
    }

    private static void installAdjRibInTables(final TablesKey tableKey, final AdjRibInTable table,
            final DOMDataTreeWriteOperations tx) {
        final var tablePath = table.path();
        table.ribSupport().createEmptyTableStructure(tx, tablePath);
        tx.merge(LogicalDatastoreType.OPERATIONAL, tablePath.node(ATTRIBUTES_NID).node(UPTODATE_NID),
            RIBNormalizedNodes.ATTRIBUTES_UPTODATE_FALSE);
        LOG.debug("Created table instance {}", tablePath);
    }

    private static void installAdjRibsOutTables(final YangInstanceIdentifier newPeerPath, final RIBSupportContext rs,
            final SendReceive sendReceive, final DOMDataTreeWriteOperations tx) {
        final var tableKey = rs.ribSupport().tablesKey();
        final var supTablesKey = NodeIdentifierWithPredicates.of(SupportedTables.QNAME, tableKey.asMap());
        final var tt = ImmutableNodes.newMapEntryBuilder().withNodeIdentifier(supTablesKey);
        for (var entry : supTablesKey.entrySet()) {
            tt.withChild(ImmutableNodes.leafNode(entry.getKey(), entry.getValue()));
        }
        if (sendReceive != null) {
            tt.withChild(ImmutableNodes.leafNode(SEND_RECEIVE, sendReceive.getName()));
        }
        tx.put(LogicalDatastoreType.OPERATIONAL, newPeerPath.node(PEER_TABLES).node(supTablesKey), tt.build());
        rs.createEmptyTableStructure(tx, newPeerPath.node(ADJRIBOUT_NID).node(TABLES_NID).node(tableKey));
    }

    @GuardedBy("this")
    private @NonNull DOMTransactionChain createDomChain() {
        var ret = domChain;
        if (ret == null) {
            LOG.info("Creating DOM peer chain {}", peerId);
            domChain = ret = rib.createPeerDOMChain();
            ret.addCallback(this);
        }
        return ret;
    }

    final synchronized void closeDomChain() {
        if (domChain != null) {
            LOG.info("Closing DOM peer chain {}", peerId);
            domChain.close();
            domChain = null;
        }
    }

    @GuardedBy("this")
    abstract boolean supportsLLGR();

    @NonNullByDefault
    static final MapEntryNode skeletonOf(final NodeIdentifierWithPredicates peerKey, final String peerId,
            final PeerRole role) {
        return ImmutableNodes.newMapEntryBuilder()
            .withNodeIdentifier(peerKey)
            .withChild(ImmutableNodes.leafNode(PEER_ID, peerId))
            .withChild(ImmutableNodes.leafNode(PEER_ROLE, role.getName()))
            .build();
    }
}
