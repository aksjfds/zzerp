const sectionNames = {
  '基础信息需求清单': 'requirements',
  '物理设备需求清单': 'equipment',
  '演练测试': 'rehearsal',
  '部署上线': 'launch',
} as const

function plainText(value: string) {
  return value.trim().replace(/\*\*(.*?)\*\*/gu, '$1').replace(/\\\|/gu, '|')
}

function tableCells(line: string) {
  return line.trim().slice(1, -1).split(/(?<!\\)\|/u).map(plainText)
}

export function readBlueprint(markdown: string) {
  const [intro = '', ...blocks] = markdown.trim().split(/^##[ \t]+/mu)
  const [title = '', ...introLines] = intro.trim().split(/\r?\n/u)
  const sections = blocks.flatMap(block => {
    const [heading = '', ...lines] = block.trim().split(/\r?\n/u)
    const name = heading.replace(/^[一二三四]、/u, '').trim()
    const kind = sectionNames[name as keyof typeof sectionNames]
    if (!kind) return []

    const [columns = [], , ...data] = lines.filter(line => line.trimStart().startsWith('|')).map(tableCells)
    const items = data.map(cells => {
      const field = (label: string) => cells[columns.indexOf(label)] ?? ''
      return {
        title: field('项目'), content: field('内容'), owner: field('责任人'), time: field('时间'),
        quantity: field('数量'), price: cells[columns.findIndex(column => column.startsWith('单价'))] ?? '',
        operation: field('操作过程'), acceptance: field('验收标准'),
      }
    }).filter(item => item.title)
    const budget = kind === 'equipment' ? items.find(item => item.title === '预算')?.price : undefined
    return [{
      kind, name, note: plainText(lines.filter(line => !line.trimStart().startsWith('|')).join(' ')),
      items: kind === 'equipment' ? items.filter(item => item.title !== '预算') : items,
      budget,
    }]
  })
  return { title: plainText(title.replace(/^#[ \t]+/u, '')), note: plainText(introLines.join(' ')), sections }
}
