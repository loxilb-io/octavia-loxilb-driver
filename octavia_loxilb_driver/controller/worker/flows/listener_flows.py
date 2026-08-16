# Copyright 2025 LoxiLB
# Licensed under the Apache License, Version 2.0

from octavia.common import constants
from oslo_config import cfg
from oslo_log import log as logging
from taskflow.patterns import linear_flow

from octavia_loxilb_driver.controller.worker.flows import l7policy_flows
from octavia_loxilb_driver.controller.worker.tasks import (
    database_tasks,
    loxilb_network_tasks,
    loxilb_tasks,
)

CONF = cfg.CONF
LOG = logging.getLogger(__name__)


class ListenerFlows:
    """Listener flows for LoxiLB driver."""
    
    def __init__(self):
        self._l7policy_flows = l7policy_flows.L7PolicyFlows()

    def get_create_listener_flow(self, topology='SINGLE'):
        """Create a listener flow.
        
        :param topology: Load balancer topology
        :returns: The flow for creating a listener
        """
        f_name = 'loxilb-create-listener-flow'
        create_listener_flow = linear_flow.Flow(f_name)
        
        # bug #13/#15: no octavia ListenerToErrorOnRevertTask — it expects the
        # amphora dict-store (listener[LOADBALANCER_ID] on revert) but the loxilb
        # store holds objects; ERROR-on-revert is owned by LoxiLBStatusListener.

        # Update status to pending create
        create_listener_flow.add(database_tasks.UpdateListenerInDB(
            name='update-listener-pending-create',
            provisioning_status=constants.PENDING_CREATE
        ))

        # Create listener in LoxiLB
        create_listener_flow.add(loxilb_tasks.CreateListenerInLoxiLB(
            name='create-listener-in-loxilb',
            requires=[constants.LOADBALANCER, constants.LISTENER]
        ))

        # #41: open the loxilb VM VIP-NIC security group for the listener
        # protocol+port. Without this, inbound client -> VIP:<listener_port> is
        # dropped by the default lb-mgmt SG (SSH+ICMP only) even though the
        # loxilb service rule is programmed. Idempotent; no-op for
        # external-cluster mode (no driver-managed VM).
        create_listener_flow.add(loxilb_network_tasks.LoxiLBOpenListenerSG(
            name='open-listener-security-group',
            requires=[constants.LOADBALANCER, constants.LISTENER]
        ))

        # Update status to active
        create_listener_flow.add(database_tasks.UpdateListenerInDB(
            name='update-listener-active',
            provisioning_status=constants.ACTIVE,
            operating_status=constants.ONLINE
        ))
        
        # Update load balancer status
        create_listener_flow.add(database_tasks.UpdateLoadBalancerInDB(
            name='update-lb-active-for-listener-create',
            requires=constants.LOADBALANCER,
            provisioning_status=constants.ACTIVE
        ))
        
        return create_listener_flow

    def get_delete_listener_flow(self, cascade=False):
        """Delete a listener flow.
        
        :param cascade: Whether to cascade delete child resources
        :returns: The flow for deleting a listener
        """
        f_name = 'loxilb-delete-listener-flow'
        delete_listener_flow = linear_flow.Flow(f_name)
        
        # bug #13/#15: octavia ListenerToErrorOnRevertTask removed (object-vs-dict
        # store); ERROR-on-revert is owned by LoxiLBStatusListener.

        # Update status to pending delete
        delete_listener_flow.add(database_tasks.UpdateListenerInDB(
            name='update-listener-pending-delete',
            provisioning_status=constants.PENDING_DELETE
        ))
        
        # Bug #24: the cascade L7-policy sub-flow referenced
        # loxilb_tasks.DeleteAllL7PoliciesInLoxiLB, which does not exist —
        # LoxiLB L7 is an unshipped v2 feature and L7 is excluded from the
        # gate load-list (GATE-07). The dead reference raised AttributeError
        # at flow-build on EVERY listener delete (cascade=True), failing the
        # op and wedging the LB in PENDING_UPDATE. Dropped here, mirroring the
        # #13/#15 removal of unsupported octavia tasks from the sub-flows.
        # (LoxiLB has no L7 objects to cascade-delete anyway.)

        # #41: close the loxilb VM VIP-NIC security group rule for the listener
        # protocol+port (symmetric to the create-path open). Best-effort; no
        # rule leak on cascade, tolerates already-gone rule/VM.
        delete_listener_flow.add(loxilb_network_tasks.LoxiLBCloseListenerSG(
            name='close-listener-security-group',
            requires=[constants.LOADBALANCER, constants.LISTENER]
        ))

        # Delete listener from LoxiLB
        delete_listener_flow.add(loxilb_tasks.DeleteListenerInLoxiLB(
            name='delete-listener-in-loxilb',
            requires=[constants.LOADBALANCER, constants.LISTENER]
        ))

        # Mark as deleted
        delete_listener_flow.add(database_tasks.MarkListenerDeletedInDB(
            name='mark-listener-deleted',
            requires=constants.LISTENER
        ))
        
        # Update load balancer status
        delete_listener_flow.add(database_tasks.UpdateLoadBalancerInDB(
            name='update-lb-active-for-listener-delete',
            requires=constants.LOADBALANCER,
            provisioning_status=constants.ACTIVE
        ))
        
        return delete_listener_flow
    
    def _get_cascade_delete_l7policies_flow(self):
        """Creates a flow to delete all L7 policies of a listener.
        
        :returns: The flow for deleting all L7 policies
        """
        cascade_flow = linear_flow.Flow('loxilb-cascade-delete-l7policies-flow')
        
        # Delete all L7 policies
        cascade_flow.add(loxilb_tasks.DeleteAllL7PoliciesInLoxiLB(  # type: ignore[attr-defined]  # L7 = v2 (unimplemented); dead flow path
            name='delete-all-l7policies',
            requires=constants.LISTENER
        ))
        
        # Mark all L7 policies as deleted in DB
        cascade_flow.add(database_tasks.MarkL7PoliciesDeletedInDB(
            name='mark-l7policies-deleted',
            requires=constants.LISTENER
        ))
        
        return cascade_flow

    def get_update_listener_flow(self, topology='SINGLE'):
        """Update a listener flow.

        bug #34: accept ``topology`` to match the controller_worker caller
        (``self._listener_flows.get_update_listener_flow(topology)``) and the
        sibling get_create_listener_flow / get_update_pool_flow /
        get_update_health_monitor_flow convention. Previously declared with no
        parameters, so the positional ``topology`` arg raised TypeError the
        instant an update RPC arrived → listener stuck PENDING_UPDATE → 300s
        tempest timeout. The SINGLE-topology update flow does not branch on
        topology; the argument is accepted for signature compatibility.

        :param topology: LB topology (SINGLE/ACTIVE_STANDBY/ACTIVE_ACTIVE).
        :returns: The flow for updating a listener
        """
        f_name = 'loxilb-update-listener-flow'
        update_listener_flow = linear_flow.Flow(f_name)

        # bug #13/#15: octavia ListenerToErrorOnRevertTask removed (object-vs-dict
        # store); ERROR-on-revert is owned by LoxiLBStatusListener.

        # #41: no SG-rule task on update. Octavia listeners are immutable on
        # `protocol` and `protocol_port` (the API rejects changing them on
        # update), so the listener's L4 port never changes after create — the
        # create-path SG-open rule remains correct for the lifetime of the
        # listener. If Octavia ever allows port changes, an open(new)/close(old)
        # pair belongs here.

        # Update status to pending update
        update_listener_flow.add(database_tasks.UpdateListenerInDB(
            name='update-listener-pending-update',
            provisioning_status=constants.PENDING_UPDATE
        ))

        # Update listener in LoxiLB
        update_listener_flow.add(loxilb_tasks.UpdateListenerInLoxiLB(
            name='update-listener-in-loxilb',
            requires=[constants.LISTENER, constants.UPDATE_DICT, constants.LOADBALANCER]
        ))

        # Update status to active
        update_listener_flow.add(database_tasks.UpdateListenerInDB(
            name='update-listener-active',
            provisioning_status=constants.ACTIVE
        ))
        
        # Update load balancer status
        update_listener_flow.add(database_tasks.UpdateLoadBalancerInDB(
            name='update-lb-active-for-listener-update',
            requires=constants.LOADBALANCER,
            provisioning_status=constants.ACTIVE
        ))
        
        return update_listener_flow
    
    def get_fully_populated_create_listener_flow(self, topology='SINGLE', listener=None):
        """Create a fully populated listener flow.
        
        :param topology: Load balancer topology
        :param listener: Listener object to create
        :returns: The flow for creating a fully populated listener
        """
        f_name = 'loxilb-fully-populated-create-listener-flow'
        if listener:
            f_name += '-' + listener.id
            
        create_listener_flow = linear_flow.Flow(f_name)
        
        # bug #13/#15: octavia ListenerToErrorOnRevertTask removed (object-vs-dict
        # store); ERROR-on-revert is owned by LoxiLBStatusListener.

        # Update status to pending create
        create_listener_flow.add(database_tasks.UpdateListenerInDB(
            name=f_name + '-pending-create',
            provisioning_status=constants.PENDING_CREATE
        ))

        # Create listener in LoxiLB
        create_listener_flow.add(loxilb_tasks.CreateListenerInLoxiLB(
            name=f_name + '-create-in-loxilb',
            requires=[constants.LOADBALANCER, constants.LISTENER]
        ))

        # #41: open the loxilb VM VIP-NIC SG for the listener protocol+port
        # (same rationale as get_create_listener_flow). Idempotent / no-op for
        # external-cluster mode.
        create_listener_flow.add(loxilb_network_tasks.LoxiLBOpenListenerSG(
            name=f_name + '-open-security-group',
            requires=[constants.LOADBALANCER, constants.LISTENER]
        ))

        # If listener has L7 policies, create them
        if listener and listener.l7policies:
            for _l7policy in listener.l7policies:
                create_listener_flow.add(
                    self._l7policy_flows.get_create_l7policy_flow(topology=topology)
                )

        # Update status to active
        create_listener_flow.add(database_tasks.UpdateListenerInDB(
            name=f_name + '-active',
            provisioning_status=constants.ACTIVE,
            operating_status=constants.ONLINE
        ))
        
        return create_listener_flow