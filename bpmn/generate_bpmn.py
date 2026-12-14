# -*- coding: utf-8 -*-
"""Generates promise_guard.bpmn (BPMN 2.0 XML with diagram layout).

    python bpmn/generate_bpmn.py

Open the result in https://demo.bpmn.io or Camunda Modeler.
"""
import os
from xml.sax.saxutils import escape

# ----------------------------------------------------------------------------- pools & lanes
POOLS = [
    # id, process id, name, x, y, w, h, lanes [(id, name, y, h)]
    ('P_Sales', 'Process_OrderToDelivery', 'Order-to-Delivery (Odoo Sales + Inventory)', 160, 60, 1620, 440,
     [('L_Sales', 'Sales', 60, 280), ('L_Warehouse', 'Warehouse', 340, 160)]),
    ('P_Guard', 'Process_PromiseGuard', 'Promise Guard (custom module: decision & analytics)', 160, 580, 1620, 520,
     [('L_Engine', 'Promise engine (live, per quotation)', 580, 280),
      ('L_Validation', 'Validation (dashboard & backtest)', 860, 240)]),
]

# ----------------------------------------------------------------------------- nodes
# id, bpmn type, name, process, lane, x, y, w, h, extra-xml
EV, GW, TK = (36, 36), (50, 50), (130, 80)
NODES = []


def node(nid, kind, name, proc, lane, x, y, size, extra=''):
    NODES.append((nid, kind, name, proc, lane, x, y, size[0], size[1], extra))


S, G = 'Process_OrderToDelivery', 'Process_PromiseGuard'
MSG = '<bpmn:messageEventDefinition id="{}_def" />'

# Order-to-Delivery
node('Start_Request', 'startEvent', 'Customer asks for a quote', S, 'L_Sales', 222, 182, EV)
node('Task_Quote', 'userTask', 'Create quotation (sale.order lines, quantity)', S, 'L_Sales', 300, 160, TK)
node('Task_Ask', 'sendTask', 'Request promise check', S, 'L_Sales', 470, 160, TK)
node('Catch_Status', 'intermediateCatchEvent', 'Status + realistic date received', S, 'L_Sales', 642, 182, EV, MSG.format('Catch_Status'))
node('Gw_Achievable', 'exclusiveGateway', 'Promise achievable?', S, 'L_Sales', 730, 175, GW)
node('Task_SendQuote', 'userTask', 'Send quotation with the promised date', S, 'L_Sales', 840, 90, TK)
node('Task_SafeDate', 'userTask', 'Promise a safe date (realistic + margin)', S, 'L_Sales', 840, 240, TK)
node('Gw_Merge', 'exclusiveGateway', '', S, 'L_Sales', 1020, 175, GW)
node('Task_Confirm', 'userTask', 'Customer accepts: confirm order (action_confirm)', S, 'L_Sales', 1110, 160, TK)
node('Task_Pick', 'task', 'Reserve and pick (stock.picking)', S, 'L_Warehouse', 1280, 380, TK)
node('Task_Ship', 'task', 'Validate delivery (stock.move done)', S, 'L_Warehouse', 1450, 380, TK)
node('End_Delivered', 'endEvent', 'Order delivered', S, 'L_Warehouse', 1632, 402, EV)

# Promise Guard - live engine
node('Start_Check', 'startEvent', 'Promise check requested', G, 'L_Engine', 222, 702, EV, MSG.format('Start_Check'))
node('Task_Snapshot', 'serviceTask', 'Read snapshot: confirmed demand + done shipments', G, 'L_Engine', 300, 680, TK)
node('Gw_History', 'exclusiveGateway', 'Shipments in the window?', G, 'L_Engine', 475, 695, GW)
node('Task_Fallback', 'serviceTask', 'Use fallback lead time (7 days)', G, 'L_Engine', 580, 600, TK)
node('Task_Mu', 'serviceTask', 'Service rate μ = units shipped / busy days', G, 'L_Engine', 580, 760, TK)
node('Task_Lead', 'serviceTask', 'Lead time = (ahead - WIP done + own) / μ', G, 'L_Engine', 750, 760, TK)
node('Gw_JoinModel', 'exclusiveGateway', '', G, 'L_Engine', 915, 695, GW)
node('Task_Slack', 'serviceTask', 'Slack = promised date - realistic date', G, 'L_Engine', 1010, 680, TK)
node('Gw_Slack', 'exclusiveGateway', 'Slack vs safety margin?', G, 'L_Engine', 1185, 695, GW)
node('Task_Safe', 'task', 'Status: Safe', G, 'L_Engine', 1290, 596, (120, 60))
node('Task_Tight', 'task', 'Status: Tight', G, 'L_Engine', 1290, 690, (120, 60))
node('Task_Over', 'task', 'Status: Overpromise', G, 'L_Engine', 1290, 784, (120, 60))
node('Gw_JoinStatus', 'exclusiveGateway', '', G, 'L_Engine', 1460, 695, GW)
node('End_Reply', 'endEvent', 'Return status + realistic date', G, 'L_Engine', 1562, 702, EV, MSG.format('End_Reply'))

# Promise Guard - validation
node('Start_Dashboard', 'startEvent', 'Manager opens Promise Guard dashboard', G, 'L_Validation', 222, 962, EV)
node('Task_Replay', 'serviceTask', 'Replay delivered orders at confirmation day', G, 'L_Validation', 300, 940, TK)
node('Task_Metrics', 'serviceTask', 'Mean error, late orders caught, L = λ·W check', G, 'L_Validation', 470, 940, TK)
node('Gw_Valid', 'exclusiveGateway', 'Model beats the promises?', G, 'L_Validation', 645, 955, GW)
node('Task_Adopt', 'userTask', 'Adopt realistic dates as the promise policy', G, 'L_Validation', 760, 880, TK)
node('Task_Tune', 'userTask', 'Tune window / safety margin', G, 'L_Validation', 760, 1005, TK)
node('End_Policy', 'endEvent', 'Promise policy validated', G, 'L_Validation', 952, 902, EV)

# ----------------------------------------------------------------------------- flows
# id, source, target, name, waypoints (None = automatic)
FLOWS = [
    ('F1', 'Start_Request', 'Task_Quote', '', None),
    ('F2', 'Task_Quote', 'Task_Ask', '', None),
    ('F3', 'Task_Ask', 'Catch_Status', '', None),
    ('F4', 'Catch_Status', 'Gw_Achievable', '', None),
    ('F5', 'Gw_Achievable', 'Task_SendQuote', 'Safe / Tight', [(755, 175), (755, 130), (840, 130)]),
    ('F6', 'Gw_Achievable', 'Task_SafeDate', 'Overpromise', [(755, 225), (755, 280), (840, 280)]),
    ('F7', 'Task_SendQuote', 'Gw_Merge', '', [(970, 130), (1045, 130), (1045, 175)]),
    ('F8', 'Task_SafeDate', 'Gw_Merge', '', [(970, 280), (1045, 280), (1045, 225)]),
    ('F9', 'Gw_Merge', 'Task_Confirm', '', None),
    ('F10', 'Task_Confirm', 'Task_Pick', '', [(1175, 240), (1175, 420), (1280, 420)]),
    ('F11', 'Task_Pick', 'Task_Ship', '', None),
    ('F12', 'Task_Ship', 'End_Delivered', '', None),

    ('G1', 'Start_Check', 'Task_Snapshot', '', None),
    ('G2', 'Task_Snapshot', 'Gw_History', '', None),
    ('G3', 'Gw_History', 'Task_Fallback', 'No', [(500, 695), (500, 640), (580, 640)]),
    ('G4', 'Gw_History', 'Task_Mu', 'Yes', [(500, 745), (500, 800), (580, 800)]),
    ('G5', 'Task_Mu', 'Task_Lead', '', None),
    ('G6', 'Task_Fallback', 'Gw_JoinModel', '', [(710, 640), (940, 640), (940, 695)]),
    ('G7', 'Task_Lead', 'Gw_JoinModel', '', [(880, 800), (940, 800), (940, 745)]),
    ('G8', 'Gw_JoinModel', 'Task_Slack', '', None),
    ('G9', 'Task_Slack', 'Gw_Slack', '', None),
    ('G10', 'Gw_Slack', 'Task_Safe', 'slack ≥ margin', [(1210, 695), (1210, 626), (1290, 626)]),
    ('G11', 'Gw_Slack', 'Task_Tight', 'small slack', None),
    ('G12', 'Gw_Slack', 'Task_Over', 'slack < 0', [(1210, 745), (1210, 814), (1290, 814)]),
    ('G13', 'Task_Safe', 'Gw_JoinStatus', '', [(1410, 626), (1485, 626), (1485, 695)]),
    ('G14', 'Task_Tight', 'Gw_JoinStatus', '', None),
    ('G15', 'Task_Over', 'Gw_JoinStatus', '', [(1410, 814), (1485, 814), (1485, 745)]),
    ('G16', 'Gw_JoinStatus', 'End_Reply', '', None),

    ('V1', 'Start_Dashboard', 'Task_Replay', '', None),
    ('V2', 'Task_Replay', 'Task_Metrics', '', None),
    ('V3', 'Task_Metrics', 'Gw_Valid', '', None),
    ('V4', 'Gw_Valid', 'Task_Adopt', 'Yes', [(670, 955), (670, 920), (760, 920)]),
    ('V5', 'Gw_Valid', 'Task_Tune', 'No', [(670, 1005), (670, 1045), (760, 1045)]),
    ('V6', 'Task_Adopt', 'End_Policy', '', None),
    ('V7', 'Task_Tune', 'Task_Replay', 're-run', [(825, 1085), (365, 1085), (365, 1020)]),
]

MESSAGE_FLOWS = [
    ('M1', 'Task_Ask', 'Start_Check', 'quotation (lines, promised date)', [(535, 240), (535, 540), (240, 540), (240, 702)]),
    ('M2', 'End_Reply', 'Catch_Status', 'status, realistic date, slack', [(1580, 702), (1580, 555), (660, 555), (660, 218)]),
]

DATA_STORE = ('DS_Odoo', 'Odoo database (sale_order, stock_move)', 1690, 520, 50, 50)
DATA_IN = [('Task_Snapshot', [(1715, 570), (1715, 590), (365, 590), (365, 680)]),
           ('Task_Replay', [(1740, 545), (1760, 545), (1760, 1095), (300, 1095), (300, 1000)])]
DATA_OUT = [('Task_Ship', [(1515, 460), (1515, 480), (1715, 480), (1715, 520)])]


# ----------------------------------------------------------------------------- helpers
def nodes_by_id():
    return {n[0]: n for n in NODES}


def auto_waypoints(src, tgt):
    _, _, _, _, _, sx, sy, sw, sh, _ = src
    _, _, _, _, _, tx, ty, tw, th, _ = tgt
    a = (sx + sw, sy + sh // 2)
    b = (tx, ty + th // 2)
    if a[1] == b[1]:
        return [a, b]
    mx = (a[0] + b[0]) // 2
    return [a, (mx, a[1]), (mx, b[1]), b]


def label_bounds(kind, x, y, w, h):
    if kind.endswith('Event') or kind.endswith('Gateway'):
        return (x - 30, y + h + 4, w + 60, 40)
    return None


# ----------------------------------------------------------------------------- build xml
def build():
    nb = nodes_by_id()
    incoming, outgoing = {}, {}
    for fid, s, t, _, _ in FLOWS:
        outgoing.setdefault(s, []).append(fid)
        incoming.setdefault(t, []).append(fid)

    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" '
           'xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" '
           'xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" '
           'xmlns:di="http://www.omg.org/spec/DD/20100524/DI" '
           'id="Definitions_PromiseGuard" targetNamespace="http://bpmn.io/schema/bpmn" '
           'exporter="promise_guard generate_bpmn.py" exporterVersion="1.0">']

    out.append('  <bpmn:collaboration id="Collab_PromiseGuard">')
    for pid, proc, name, *_ in POOLS:
        out.append(f'    <bpmn:participant id="{pid}" name="{escape(name)}" processRef="{proc}" />')
    for mid, s, t, name, _ in MESSAGE_FLOWS:
        out.append(f'    <bpmn:messageFlow id="{mid}" name="{escape(name)}" sourceRef="{s}" targetRef="{t}" />')
    out.append('  </bpmn:collaboration>')

    for pid, proc, name, x, y, w, h, lanes in POOLS:
        out.append(f'  <bpmn:process id="{proc}" isExecutable="false">')
        out.append(f'    <bpmn:laneSet id="LaneSet_{proc}">')
        for lid, lname, *_ in lanes:
            out.append(f'      <bpmn:lane id="{lid}" name="{escape(lname)}">')
            for n in NODES:
                if n[4] == lid:
                    out.append(f'        <bpmn:flowNodeRef>{n[0]}</bpmn:flowNodeRef>')
            out.append('      </bpmn:lane>')
        out.append('    </bpmn:laneSet>')
        if proc == 'Process_PromiseGuard':
            out.append(f'    <bpmn:dataStoreReference id="{DATA_STORE[0]}" name="{escape(DATA_STORE[1])}" />')
        for nid, kind, nname, nproc, *_rest in NODES:
            if nproc != proc:
                continue
            extra = nb[nid][9]
            body = [f'      <bpmn:incoming>{f}</bpmn:incoming>' for f in incoming.get(nid, [])]
            body += [f'      <bpmn:outgoing>{f}</bpmn:outgoing>' for f in outgoing.get(nid, [])]
            ins = [i for i, (t, _) in enumerate(DATA_IN) if t == nid]
            if ins:
                body.append(f'      <bpmn:property id="Prop_{nid}" name="__targetRef_placeholder" />')
                for i in ins:
                    body.append(f'      <bpmn:dataInputAssociation id="DIA_{i}"><bpmn:sourceRef>{DATA_STORE[0]}'
                                f'</bpmn:sourceRef><bpmn:targetRef>Prop_{nid}</bpmn:targetRef></bpmn:dataInputAssociation>')
            for i, (t, _) in enumerate(DATA_OUT):
                if t == nid:
                    body.append(f'      <bpmn:dataOutputAssociation id="DOA_{i}"><bpmn:targetRef>{DATA_STORE[0]}'
                                f'</bpmn:targetRef></bpmn:dataOutputAssociation>')
            if extra:
                body.append('      ' + extra)
            out.append(f'    <bpmn:{kind} id="{nid}" name="{escape(nname)}">')
            out.extend(body)
            out.append(f'    </bpmn:{kind}>')
        for fid, s, t, fname, _ in FLOWS:
            if nb[s][3] == proc:
                out.append(f'    <bpmn:sequenceFlow id="{fid}" name="{escape(fname)}" sourceRef="{s}" targetRef="{t}" />')
        out.append('  </bpmn:process>')

    # ---------------- diagram
    out.append('  <bpmndi:BPMNDiagram id="Diagram_PromiseGuard">')
    out.append('    <bpmndi:BPMNPlane id="Plane_PromiseGuard" bpmnElement="Collab_PromiseGuard">')
    for pid, proc, name, x, y, w, h, lanes in POOLS:
        out.append(f'      <bpmndi:BPMNShape id="{pid}_di" bpmnElement="{pid}" isHorizontal="true">'
                   f'<dc:Bounds x="{x}" y="{y}" width="{w}" height="{h}" /></bpmndi:BPMNShape>')
        for lid, lname, ly, lh in lanes:
            out.append(f'      <bpmndi:BPMNShape id="{lid}_di" bpmnElement="{lid}" isHorizontal="true">'
                       f'<dc:Bounds x="{x + 30}" y="{ly}" width="{w - 30}" height="{lh}" /></bpmndi:BPMNShape>')
    for nid, kind, nname, proc, lane, x, y, w, h, _ in NODES:
        marker = ' isMarkerVisible="true"' if kind == 'exclusiveGateway' else ''
        lb = label_bounds(kind, x, y, w, h)
        label = (f'<bpmndi:BPMNLabel><dc:Bounds x="{lb[0]}" y="{lb[1]}" width="{lb[2]}" height="{lb[3]}" />'
                 f'</bpmndi:BPMNLabel>') if lb and nname else ''
        out.append(f'      <bpmndi:BPMNShape id="{nid}_di" bpmnElement="{nid}"{marker}>'
                   f'<dc:Bounds x="{x}" y="{y}" width="{w}" height="{h}" />{label}</bpmndi:BPMNShape>')
    ds = DATA_STORE
    out.append(f'      <bpmndi:BPMNShape id="{ds[0]}_di" bpmnElement="{ds[0]}"><dc:Bounds x="{ds[2]}" y="{ds[3]}" '
               f'width="{ds[4]}" height="{ds[5]}" /><bpmndi:BPMNLabel><dc:Bounds x="{ds[2] + 56}" y="{ds[3] + 10}" '
               f'width="120" height="27" /></bpmndi:BPMNLabel></bpmndi:BPMNShape>')

    def edge(eid, element, pts, name=''):
        wp = ''.join(f'<di:waypoint x="{px}" y="{py}" />' for px, py in pts)
        label = ''
        if name:
            lx, ly = pts[1] if len(pts) > 2 else pts[0]
            label = (f'<bpmndi:BPMNLabel><dc:Bounds x="{lx + 6}" y="{ly - 18}" width="110" height="14" />'
                     f'</bpmndi:BPMNLabel>')
        out.append(f'      <bpmndi:BPMNEdge id="{eid}_di" bpmnElement="{element}">{wp}{label}</bpmndi:BPMNEdge>')

    for fid, s, t, fname, pts in FLOWS:
        edge(fid, fid, pts or auto_waypoints(nb[s], nb[t]), fname)
    for mid, s, t, name, pts in MESSAGE_FLOWS:
        edge(mid, mid, pts, name)
    for i, (_, pts) in enumerate(DATA_IN):
        edge(f'DIA_{i}', f'DIA_{i}', pts)
    for i, (_, pts) in enumerate(DATA_OUT):
        edge(f'DOA_{i}', f'DOA_{i}', pts)
    out.append('    </bpmndi:BPMNPlane>')
    out.append('  </bpmndi:BPMNDiagram>')
    out.append('</bpmn:definitions>')
    return '\n'.join(out) + '\n'


if __name__ == '__main__':
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'promise_guard.bpmn')
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(build())
    print('written', path)
