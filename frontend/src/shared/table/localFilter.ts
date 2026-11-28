type Row = Record<string, any>
export function localFilter<T extends Row>(rows: T[], keyword: string, keys: string[], accept: (row: T) => boolean = () => true): T[] {
  const term = keyword.trim().toLocaleLowerCase()
  function values(row: Row): string[] {
    const result = keys.map(key => row[key]).filter(value => value != null && typeof value !== 'object').map(String)
    for (const key of ['order', 'plan', 'product', 'component', 'assignment', 'repair']) {
      if (row[key] && typeof row[key] === 'object') result.push(...values(row[key]))
    }
    for (const key of ['children', 'items', 'tickets', 'products', 'materials']) {
      for (const child of row[key] || []) result.push(...values(child))
    }
    return result
  }
  return rows.filter(row => accept(row) && (!term || values(row).some(value => value.toLocaleLowerCase().includes(term))
    || (row.children || row.items || row.tickets || []).some((child: Row) => values(child).some(value => value.toLocaleLowerCase().includes(term)))))
}
