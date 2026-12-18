import { useState } from 'react'
import map from '../voivodeship-map.json'

interface Props {
  selected: string[]
  onToggle: (name: string) => void
}

export function VoivodeshipMap({ selected, onToggle }: Props) {
  const [activeName, setActiveName] = useState<string | null>(null)

  return (
    <div className="voivodeship-map">
      <svg viewBox={map.viewBox} role="group" aria-label="Wybór województw">
        {map.regions.map(region => (
          <path
            key={region.name}
            d={region.path}
            fillRule="evenodd"
            className={`voivodeship-region${selected.includes(region.name) ? ' selected' : ''}`}
            role="button"
            tabIndex={0}
            aria-label={`Województwo ${region.name}`}
            aria-pressed={selected.includes(region.name)}
            onMouseEnter={() => setActiveName(region.name)}
            onMouseLeave={() => setActiveName(null)}
            onFocus={() => setActiveName(region.name)}
            onBlur={() => setActiveName(null)}
            onClick={() => onToggle(region.name)}
            onKeyDown={event => {
              if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault()
                onToggle(region.name)
              }
            }}
          >
            <title>{region.name}</title>
          </path>
        ))}
        {map.regions.flatMap(region => region.capitals.map(capital => (
          <circle key={capital.name} className="voivodeship-capital" cx={capital.x} cy={capital.y} r="3.3" />
        )))}
      </svg>
      <p className="voivodeship-map-caption" aria-live="polite">
        {activeName ?? 'Wybierz województwa na mapie'}
      </p>
    </div>
  )
}
