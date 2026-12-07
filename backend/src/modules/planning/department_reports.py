"""Authorized previews and XLSX exports from the same department report rows."""

from itertools import islice

from domain.production_operations import DEPARTMENT_NAMES
from domain.time import business_now
from query_filters import search_term

from database import SessionLocal
from modules.errors import DomainError
from modules.planning.department_report_layouts import DEPARTMENT_REPORTS, LAYOUTS
from modules.planning.department_report_queries import (
    grinding_rows,
    issue_rows,
    outsource_rows,
    qc_rows,
)
from modules.planning.report_workbook import ReportColumn, ReportSheet, build_workbook


def authorize(code, filters, scope):
    if code not in DEPARTMENT_REPORTS or (scope is not None and scope != code):
        raise DomainError('department_report_denied', '只能查看本人部门开放的报表', status_code=403)
    if filters.report_type not in DEPARTMENT_REPORTS[code]:
        raise DomainError('department_report_type', '该部门不提供此类报表', status_code=403)


def report_rows(session, code, filters, *, offset=0, size=200):
    generators = {'issues': lambda: issue_rows(session, code, filters, offset=offset, size=size),
                  'grinding_workers': lambda: grinding_rows(session, filters, scope=code),
                  'qc_workers': lambda: qc_rows(session, filters, scope=code, offset=offset, size=size),
                  'outsource': lambda: outsource_rows(session, filters, scope=code, offset=offset, size=size)}
    field_terms = [(key, value.casefold()) for key, value in (
        ('product', filters.product), ('worker', filters.worker), ('process', filters.process), ('vendor', filters.vendor)
    ) if value]
    searchable = ['plan_no', 'product', 'material']
    if filters.report_type in {'grinding_workers', 'qc_workers'}:
        searchable.append('worker')
    if filters.report_type in {'grinding_workers', 'outsource'}:
        searchable.append('process')
    if filters.report_type == 'outsource':
        searchable.append('vendor')
    term = search_term(filters.table_filters).casefold()
    for row in generators[filters.report_type]():
        if any(value not in ((row.get('product', '') + ' ' + row.get('material', '')) if key == 'product' else (row.get(key) or '')).casefold()
               for key, value in field_terms):
            continue
        if term and not any(term in str(row.get(key) or '').casefold() for key in searchable):
            continue
        if row.get('material'):
            row = row | {'material_no': row.get('material_no') or (row['material'].split(' · ', 1)[0] if ' · ' in row['material'] else ''),
                'material': row['material'].split(' · ', 1)[-1]}
        yield row


def sorted_report_rows(session, code, filters):
    rows = report_rows(session, code, filters)
    query = filters.table_filters
    if not query or not query.time_field:
        return rows
    fields = LAYOUTS[filters.report_type][3]
    allowed = {field.key for field in fields if field.key == 'time' or field.key.endswith('_at')}
    if query.time_field not in allowed:
        raise DomainError('report_sort_invalid', '不支持此时间字段排序', status_code=422)
    present, missing = [], []
    for row in rows:
        (present if row.get(query.time_field) else missing).append(row)
    present.sort(key=lambda row: row[query.time_field], reverse=query.time_order == 'desc')
    return present + missing


def preview_department_report(code, filters, *, department_scope):
    authorize(code, filters, department_scope)
    code = department_scope or code
    title, date_label, note, fields = LAYOUTS[filters.report_type]
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        name = DEPARTMENT_NAMES[code]
        start = (filters.page - 1) * filters.page_size
        end = start + filters.page_size
        if filters.include_total:
            selected, total = [], 0
            for total, row in enumerate(sorted_report_rows(session, code, filters), 1):
                if start < total <= end:
                    selected.append(row)
            has_more = total > end
        else:
            query = filters.table_filters
            can_page_in_sql = (filters.report_type != 'grinding_workers' and not any(
                (filters.product, filters.worker, filters.process, filters.vendor, search_term(query), query and query.time_field)))
            if can_page_in_sql:
                rows = report_rows(session, code, filters, offset=start, size=filters.page_size + 1)
                selected = list(islice(rows, filters.page_size + 1))
            else:
                selected = list(islice(sorted_report_rows(session, code, filters), start, end + 1))
            has_more = len(selected) > filters.page_size
            selected = selected[:filters.page_size]
            total = None
        return {'title': title, 'department': name, 'date_label': date_label, 'note': note,
            'columns': [{'key': field.key, 'label': field.label, 'numeric': field.numeric} for field in fields],
            'data': selected, 'total': total, 'has_more': has_more}


def export_department_report(code, filters, *, department_scope):
    authorize(code, filters, department_scope)
    code = department_scope or code
    title, date_label, _note, fields = LAYOUTS[filters.report_type]
    with SessionLocal() as session:
        session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})
        name = DEPARTMENT_NAMES[code]
        columns = tuple(ReportColumn(field.label, 18 if field.numeric else 25) for field in fields)
        rows = (tuple(int(row[field.key]) if field.numeric and row[field.key] is not None else row[field.key]
                      for field in fields) for row in sorted_report_rows(session, code, filters))
        orders = '、'.join(filters.plan_nos[:3]) + (f' 等{len(filters.plan_nos)}个计划' if len(filters.plan_nos) > 3 else '')
        selection = '；'.join(f'{label}：{value}' for label, value in (
            ('搜索', search_term(filters.table_filters)), ('计划', orders), ('产品', filters.product), ('工人', filters.worker),
            ('工艺', filters.process), ('厂商', filters.vendor)) if value)
        subtitle = f'{name} · {date_label}：{filters.date_from or "不限"} 至 {filters.date_to or "不限"} · 导出时间：{business_now():%Y-%m-%d %H:%M}\n{selection}'
        return build_workbook((ReportSheet(title, columns, rows),), subtitle), f'{name}-{title}.xlsx'
