/*
 * Copyright (c) 2013 Cisco Systems, Inc. and others.  All rights reserved.
 *
 * This program and the accompanying materials are made available under the
 * terms of the Eclipse Public License v1.0 which accompanies this distribution,
 * and is available at http://www.eclipse.org/legal/epl-v10.html
 */
package org.opendaylight.bgpcep.topology;

import static java.util.Objects.requireNonNull;

import org.opendaylight.yang.gen.v1.urn.tbd.params.xml.ns.yang.network.topology.rev131021.network.topology.Topology;
import org.opendaylight.yang.gen.v1.urn.tbd.params.xml.ns.yang.network.topology.rev131021.network.topology.TopologyKey;
import org.opendaylight.yangtools.binding.DataObjectIdentifier.WithKey;

public class DefaultTopologyReference implements TopologyReference {
    private final WithKey<Topology, TopologyKey> instanceIdentifier;

    public DefaultTopologyReference(final WithKey<Topology, TopologyKey> instanceIdentifier) {
        this.instanceIdentifier = requireNonNull(instanceIdentifier);
    }

    @Override
    public final WithKey<Topology, TopologyKey> getInstanceIdentifier() {
        return instanceIdentifier;
    }
}
