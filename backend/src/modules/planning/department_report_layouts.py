"""Fixed department report columns; no business queries or mutable state."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    numeric: bool = False


IDENTITY = (Field('product', '产品'), Field('material', '配件'), Field('plan_no', '计划号'), Field('version_value', '版本'))
QUALITY = (Field('good', '合格', True), Field('scrap', '报废', True), Field('rework', '返修', True), Field('lost', '遗失', True))
ISSUES = (Field('type', '类型'), *IDENTITY, Field('ticket', '交接单号'), Field('target', '接收部门'),
    Field('quantity', '交出数量', True), Field('received', '实收数量', True), Field('status', '交接状态'), Field('receiver', '接收人'),
    Field('actor', '出料人'), Field('time', '出料时间'), Field('received_at', '接收时间'), Field('note', '备注'))
GRINDING = (Field('worker', '工人'), Field('process', '原计件工艺'), *IDENTITY, Field('ticket', '计件交接单'),
    Field('quantity', '经手数量', True), Field('first_quantity', '首检数', True), Field('first_good', '首检合格', True),
    Field('first_defective', '首检不良', True), Field('good', '归属合格', True), Field('scrap', '归属报废', True),
    Field('defective', '归属不良', True), Field('lost', '归属遗失', True), Field('pending', '未结数量', True),
    Field('basis', '统计口径'), Field('time', '原始交接时间'))
QC = (Field('worker', 'QC工人'), *IDENTITY, Field('ticket', '来料交接单'), Field('assignment', '派工单'),
    Field('round', '检验类型'), Field('quantity', '派工数', True), Field('inspected', '已检数', True),
    Field('pending', '待检数', True), *QUALITY, Field('time', '派工时间'), Field('inspected_at', '质检时间'))
OUTSOURCE = (Field('type', '类型'), *IDENTITY, Field('dispatch', '外发记录'), Field('process', '委外工艺'),
    Field('vendor', '加工厂商'), Field('quantity', '外发数量', True), Field('returned', '累计回料', True),
    Field('pending', '厂商在外', True), Field('time', '外发时间'), Field('returned_at', '最近回料时间'),
    Field('actor', '操作人'), Field('note', '备注'))
LAYOUTS = {
    'issues': ('出料报表', '出料日期', '仅统计已确认的有效交接票；待接收数量留空，差异不等同报废或遗失。', ISSUES),
    'grinding_workers': ('磨房工人质检表', '原始交接日期', '按原始交接日期筛选（含仓库来料返修），质量结果截至查询时；首检单列，其余结果按经手轮次累计，跨部门后续结果不计原工人。', GRINDING),
    'qc_workers': ('QC工人工作表', '派工日期', '按派工日期筛选，质检结果截至查询时；初检、复检分列记录，已撤回记录不计。', QC),
    'outsource': ('委外加工表', '外发日期', '按外发日期筛选，累计回料及在外数量截至查询时；包含普通外发及返修退货。', OUTSOURCE),
}
DEPARTMENT_REPORTS = {
    'stamp': ('issues',), 'cnc': ('issues',), 'vibration': ('issues',), 'laser': ('issues',), 'assembly': ('issues',),
    'grinding': ('issues', 'grinding_workers'), 'qc': ('issues', 'qc_workers'), 'outsource': ('outsource',),
}
