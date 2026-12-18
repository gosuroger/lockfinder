export function toggleVoivodeship(selected: string[], name: string): string[] {
  return selected.includes(name) ? selected.filter(value => value !== name) : [...selected, name]
}
