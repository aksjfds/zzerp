// QR Model 2, versions 1–16, error correction M: total codewords, ECC per block, block count.
const versions = [
  [26, 10, 1], [44, 16, 1], [70, 26, 1], [100, 18, 2], [134, 24, 2], [172, 16, 4],
  [196, 18, 4], [242, 22, 4], [292, 22, 5], [346, 26, 5], [404, 30, 5], [466, 22, 8],
  [532, 22, 9], [581, 24, 9], [655, 24, 10], [733, 28, 10],
] as const

const [maxCodewords, maxEcc, maxBlocks] = versions[15]
export const maxQrTextBytes = maxCodewords - maxEcc * maxBlocks - 4

function multiply(a: number, b: number) {
  let product = 0
  for (let bit = 7; bit >= 0; bit--) {
    product = (product << 1) ^ ((product >>> 7) * 0x11d)
    product ^= ((b >>> bit) & 1) * a
  }
  return product
}

function correctionPolynomial(degree: number) {
  const coefficients = new Uint8Array(degree)
  coefficients[degree - 1] = 1
  for (let power = 0, root = 1; power < degree; power++, root = multiply(root, 2)) {
    for (let i = 0; i < degree; i++) {
      coefficients[i] = multiply(coefficients[i]!, root) ^ (coefficients[i + 1] ?? 0)
    }
  }
  return coefficients
}

function correctionBytes(data: Uint8Array, polynomial: Uint8Array) {
  const remainder = new Uint8Array(polynomial.length)
  for (const byte of data) {
    const factor = byte ^ remainder[0]!
    remainder.copyWithin(0, 1)
    remainder[remainder.length - 1] = 0
    for (let i = 0; i < remainder.length; i++) remainder[i] = remainder[i]! ^ multiply(polynomial[i]!, factor)
  }
  return remainder
}

function encodeData(payload: Uint8Array, version: number, capacity: number) {
  const bits: number[] = []
  function append(value: number, length: number) {
    for (let bit = length - 1; bit >= 0; bit--) bits.push((value >>> bit) & 1)
  }
  append(7, 4) // ECI 26 declares UTF-8 to barcode readers.
  append(26, 8)
  append(4, 4) // Byte mode.
  append(payload.length, version < 10 ? 8 : 16)
  for (const byte of payload) append(byte, 8)
  append(0, Math.min(4, capacity * 8 - bits.length))
  append(0, (8 - bits.length % 8) % 8)

  const data = new Uint8Array(capacity)
  for (let i = 0; i < bits.length; i++) data[i >>> 3] = data[i >>> 3]! | (bits[i]! << (7 - i % 8))
  for (let i = bits.length / 8, pad = 0xec; i < capacity; i++, pad ^= 0xfd) data[i] = pad
  return data
}

function interleave(data: Uint8Array, codewords: number, ecc: number, count: number) {
  const shortLength = Math.floor(codewords / count) - ecc
  const shortCount = count - codewords % count
  const polynomial = correctionPolynomial(ecc)
  const blocks = []
  for (let block = 0, offset = 0; block < count; block++) {
    const end = offset + shortLength + Number(block >= shortCount)
    const bytes = data.subarray(offset, end)
    blocks.push({ bytes, correction: correctionBytes(bytes, polynomial) })
    offset = end
  }
  const result: number[] = []
  for (let i = 0; i <= shortLength; i++) {
    for (const block of blocks) if (i < block.bytes.length) result.push(block.bytes[i]!)
  }
  for (let i = 0; i < ecc; i++) for (const block of blocks) result.push(block.correction[i]!)
  return result
}

type WriteModule = (x: number, y: number, dark: number) => void

function drawFormat(size: number, mask: number, write: WriteModule) {
  let remainder = mask // The format field's two error correction bits are both zero for M.
  for (let i = 0; i < 10; i++) remainder = (remainder << 1) ^ ((remainder >>> 9) * 0x537)
  const word = ((mask << 10) | remainder) ^ 0x5412
  const bit = (i: number) => (word >>> i) & 1
  for (let i = 0; i < 6; i++) write(8, i, bit(i))
  write(8, 7, bit(6))
  write(8, 8, bit(7))
  write(7, 8, bit(8))
  for (let i = 9; i < 15; i++) write(14 - i, 8, bit(i))
  for (let i = 0; i < 8; i++) write(size - 1 - i, 8, bit(i))
  for (let i = 8; i < 15; i++) write(8, size - 15 + i, bit(i))
  write(8, size - 8, 1)
}

function drawFunctions(version: number, size: number, write: WriteModule) {
  for (let i = 0; i < size; i++) {
    write(6, i, 1 - i % 2)
    write(i, 6, 1 - i % 2)
  }
  for (const [cx, cy] of [[3, 3], [size - 4, 3], [3, size - 4]] as const) {
    for (let y = Math.max(0, cy - 4); y <= Math.min(size - 1, cy + 4); y++) {
      for (let x = Math.max(0, cx - 4); x <= Math.min(size - 1, cx + 4); x++) {
        const distance = Math.max(Math.abs(x - cx), Math.abs(y - cy))
        write(x, y, Number(distance !== 2 && distance !== 4))
      }
    }
  }
  if (version > 1) {
    const count = Math.floor(version / 7) + 2
    const step = 2 * Math.ceil((size - 13) / (2 * (count - 1)))
    const centers = [6, ...Array.from({ length: count - 1 }, (_, i) => size - 7 - (count - 2 - i) * step)]
    for (const y of centers) for (const x of centers) {
      if ((x === 6 && (y === 6 || y === size - 7)) || (y === 6 && x === size - 7)) continue
      for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) {
        write(x + dx, y + dy, Number(Math.max(Math.abs(dx), Math.abs(dy)) !== 1))
      }
    }
  }
  drawFormat(size, 0, write)
  if (version >= 7) {
    let remainder = version
    for (let i = 0; i < 12; i++) remainder = (remainder << 1) ^ ((remainder >>> 11) * 0x1f25)
    const word = (version << 12) | remainder
    for (let i = 0; i < 18; i++) {
      const x = size - 11 + i % 3, y = Math.floor(i / 3), bit = (word >>> i) & 1
      write(x, y, bit)
      write(y, x, bit)
    }
  }
}

const masks = [
  (x: number, y: number) => (x + y) % 2 === 0,
  (_x: number, y: number) => y % 2 === 0,
  (x: number) => x % 3 === 0,
  (x: number, y: number) => (x + y) % 3 === 0,
  (x: number, y: number) => (Math.floor(y / 2) + Math.floor(x / 3)) % 2 === 0,
  (x: number, y: number) => (x * y) % 2 + (x * y) % 3 === 0,
  (x: number, y: number) => ((x * y) % 2 + (x * y) % 3) % 2 === 0,
  (x: number, y: number) => ((x + y) % 2 + (x * y) % 3) % 2 === 0,
]

function linePenalty(line: string) {
  let result = 0
  for (const run of line.match(/0{5,}|1{5,}/gu) ?? []) result += run.length - 2
  const finderLike = `0000${line}0000`.match(/(?=00001011101|10111010000)/gu)
  return result + 40 * (finderLike?.length ?? 0)
}

function maskPenalty(cells: Uint8Array, size: number) {
  let result = 0, dark = 0
  for (let y = 0; y < size; y++) {
    let row = '', column = ''
    for (let x = 0; x < size; x++) {
      const i = y * size + x, value = cells[i]!
      row += value
      column += cells[x * size + y]!
      dark += value
      if (x && y && value === cells[i - 1] && value === cells[i - size] && value === cells[i - size - 1]) result += 3
    }
    result += linePenalty(row) + linePenalty(column)
  }
  return result + 10 * Math.floor(Math.abs(dark * 20 - cells.length * 10) / cells.length)
}

export function qrModules(text: string) {
  const payload = new TextEncoder().encode(text)
  const index = versions.findIndex(([total, ecc, blocks], i) => payload.length <= total - ecc * blocks - (i < 9 ? 3 : 4))
  const specification = versions[index]
  if (!specification) throw new RangeError('二维码内容超出容量')
  const [codewords, ecc, blocks] = specification
  const version = index + 1, size = 17 + 4 * version
  const bytes = interleave(encodeData(payload, version, codewords - ecc * blocks), codewords, ecc, blocks)
  const cells = new Uint8Array(size * size), reserved = new Uint8Array(size * size)
  drawFunctions(version, size, (x, y, value) => { const i = y * size + x; cells[i] = value; reserved[i] = 1 })

  let bit = 0
  for (let right = size - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5
    const upwards = ((right + 1) & 2) === 0
    for (let row = 0; row < size; row++) {
      const y = upwards ? size - 1 - row : row
      for (const x of [right, right - 1]) {
        const i = y * size + x
        if (reserved[i]) continue
        cells[i] = ((bytes[bit >>> 3] ?? 0) >>> (7 - bit % 8)) & 1
        bit++
      }
    }
  }

  let best = cells, score = Infinity
  for (const [mask, invert] of masks.entries()) {
    const candidate = cells.slice()
    for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
      const i = y * size + x
      if (!reserved[i] && invert(x, y)) candidate[i] = candidate[i]! ^ 1
    }
    drawFormat(size, mask, (x, y, value) => { candidate[y * size + x] = value })
    const penalty = maskPenalty(candidate, size)
    if (penalty < score) { best = candidate; score = penalty }
  }
  return { size, cells: best }
}
