export function labelName(label: string): string {
  const separator = label.indexOf(' · ')
  return separator < 0 ? label : label.slice(separator + 3)
}
