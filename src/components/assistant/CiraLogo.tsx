import { useId } from 'react';

export type Destello = { tipo: 'exito' | 'error'; id: number };

type Props = {
  size?: number;
  /** Mientras CIRA piensa, un trazo de luz recorre el triángulo y el centro late. */
  activa?: boolean;
  /** En reposo "respira" (solo el logo principal; los avatares de los mensajes quedan quietos). */
  respira?: boolean;
  /** Destello verde (cambios aplicados) o rojo (error). Cada id nuevo lo repite. */
  destello?: Destello | null;
};

// Triángulo equilátero con la punta a la derecha, abierto en el lado izquierdo (como una C invertida).
const TRAZO = 'M26 36 L26 17.7 L82 50 L26 82.3 L26 64';
const CENTRO = { x: 44.7, y: 50 };

/** Identidad visual de CIRA: triángulo naranja de esquinas suaves con un triangulito en el centro. */
export default function CiraLogo({ size = 40, activa = false, respira = false, destello = null }: Props) {
  const id = useId();
  return (
    <span
      aria-hidden
      className={`relative inline-flex shrink-0 ${respira && !activa ? 'cira-respirar' : ''} ${destello?.tipo === 'error' ? 'cira-sacudir' : ''}`}
      key={destello?.tipo === 'error' ? destello.id : undefined}
      style={{ width: size, height: size }}
    >
      <svg key={String(activa)} viewBox="0 0 100 100" width={size} height={size}>
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#FFC266" />
            <stop offset="0.5" stopColor="#FF8000" />
            <stop offset="1" stopColor="#E65C00" />
          </linearGradient>
        </defs>
        <path d={TRAZO} fill="none" stroke="#FF8000" strokeOpacity={0.15} strokeWidth={11} strokeLinecap="round" strokeLinejoin="round" />
        <path
          d={TRAZO}
          fill="none"
          stroke={`url(#${id})`}
          strokeWidth={11}
          strokeLinecap="round"
          strokeLinejoin="round"
          pathLength={1}
          strokeDasharray={activa ? '0.3 0.7' : '1 1'}
          className={activa ? 'cira-recorrer' : 'cira-dibujar'}
        />
        <polygon
          points={`${CENTRO.x - 3.4},${CENTRO.y - 5.8} ${CENTRO.x + 6.7},${CENTRO.y} ${CENTRO.x - 3.4},${CENTRO.y + 5.8}`}
          fill="#FF8000"
          stroke="#FF8000"
          strokeWidth={4}
          strokeLinejoin="round"
          className={activa ? 'animate-pulse' : ''}
        />
      </svg>
      {destello && (
        <span
          key={destello.id}
          className={`cira-destello pointer-events-none absolute inset-0 rounded-full border-2 ${
            destello.tipo === 'exito' ? 'border-emerald-400 bg-emerald-400/30' : 'border-red-500 bg-red-500/30'
          }`}
        />
      )}
    </span>
  );
}
