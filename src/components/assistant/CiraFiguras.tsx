// Muestras de figuras para CIRA (temporal, hasta elegir una).
import { useEffect, useId, useState, type ReactNode } from 'react';

export type EstadoFigura = 'reposo' | 'pensando' | 'exito' | 'error';
type Props = { estado: EstadoFigura; size: number };

const caja = (size: number) => ({ width: size, height: size });

/** Efectos comunes de éxito (destello verde) y error (sacudida y destello rojo). */
export function Marco({ estado, size, children }: Props & { children: ReactNode }) {
  const destello = estado === 'exito' || estado === 'error';
  return (
    <span className={`relative inline-flex items-center justify-center ${estado === 'error' ? 'cira-sacudir' : ''}`} style={caja(size)}>
      {children}
      {destello && (
        <span
          className={`cira-destello pointer-events-none absolute inset-0 rounded-full border-2 ${
            estado === 'exito' ? 'border-emerald-400 bg-emerald-400/30' : 'border-red-500 bg-red-500/30'
          }`}
        />
      )}
    </span>
  );
}

/** 1. Gota líquida que cambia de forma. */
export function Gota({ estado, size }: Props) {
  const forma = estado === 'pensando' ? 'cira-gota-rapida' : 'cira-gota';
  return (
    <span className={`relative inline-flex ${estado === 'exito' ? 'cira-aplastar' : ''}`} style={caja(size)}>
      <span className={`absolute -inset-1 bg-linear-to-br from-amber-300 via-[#FF8000] to-orange-600 opacity-50 blur-md ${forma}`} />
      <span className={`absolute inset-0 bg-linear-to-br from-[#FFC266] via-[#FF8000] to-[#E65C00] ${forma}`} />
      <span className="absolute left-[26%] top-[20%] h-[20%] w-[20%] rounded-full bg-white/60 blur-[2px]" />
    </span>
  );
}

/** 2. Caja isométrica: se abre al pensar y se cierra al registrar. */
export function Caja({ estado, size }: Props) {
  const tapa = estado === 'pensando' ? 'cira-tapa' : estado === 'exito' ? 'cira-cerrar' : '';
  return (
    <svg viewBox="0 0 100 100" width={size} height={size} className={estado === 'reposo' ? 'cira-flotar' : ''} aria-hidden>
      <polygon points="15,35 50,55 50,90 15,70" fill="#FF8000" />
      <polygon points="50,55 85,35 85,70 50,90" fill="#D95F00" />
      <polygon points="50,15 85,35 50,55 15,35" fill="#7A3300" />
      {estado === 'pensando' &&
        [
          { x: 42, y: 34, d: '0s' },
          { x: 53, y: 30, d: '0.4s' },
          { x: 61, y: 36, d: '0.8s' },
        ].map((c) => (
          <circle key={c.x} cx={c.x} cy={c.y} r={2.6} fill="#FFC266" className="cira-chispa" style={{ animationDelay: c.d, transformBox: 'fill-box' }} />
        ))}
      <g className={tapa}>
        <polygon points="50,15 85,35 50,55 15,35" fill="#FFB347" />
        <polyline points="15,35 50,55 85,35" fill="none" stroke="#fff" strokeOpacity={0.35} strokeWidth={1.5} />
      </g>
    </svg>
  );
}

/** 3. Núcleo con órbitas. */
export function Orbitas({ estado, size }: Props) {
  const id = useId();
  const pensando = estado === 'pensando';
  return (
    <svg key={String(pensando)} viewBox="0 0 100 100" width={size} height={size} aria-hidden>
      <defs>
        <radialGradient id={id} cx="0.35" cy="0.3">
          <stop offset="0" stopColor="#FFD199" />
          <stop offset="0.55" stopColor="#FF8000" />
          <stop offset="1" stopColor="#C24E00" />
        </radialGradient>
      </defs>
      {[0, 60, 120].map((angulo, i) => (
        <g key={angulo} transform={`rotate(${angulo} 50 50)`}>
          <ellipse cx={50} cy={50} rx={42} ry={15} fill="none" stroke="#FF8000" strokeOpacity={0.35} strokeWidth={1.5} />
          <circle r={3.5} fill="#FF8000">
            <animateMotion
              dur={`${pensando ? 0.9 + i * 0.25 : 4 + i * 1.5}s`}
              repeatCount="indefinite"
              path="M8,50 a42,15 0 1,0 84,0 a42,15 0 1,0 -84,0"
            />
          </circle>
        </g>
      ))}
      <circle cx={50} cy={50} r={15} fill={`url(#${id})`} className={pensando ? 'animate-pulse' : ''} />
    </svg>
  );
}

/** 4. Barras que se mueven como una voz. */
export function Ondas({ estado, size }: Props) {
  const pensando = estado === 'pensando';
  return (
    <span className="flex items-center justify-center gap-[7%]" style={caja(size)} aria-hidden>
      {[0, 0.2, 0.4, 0.1, 0.3].map((demora, i) => (
        <span
          key={i}
          className={`h-[80%] w-[11%] rounded-full bg-linear-to-b from-[#FFB347] via-[#FF8000] to-[#E65C00] ${pensando ? 'cira-barra' : 'cira-barra-suave'}`}
          style={{ animationDelay: `${demora * (pensando ? 1 : 3)}s` }}
        />
      ))}
    </span>
  );
}

/** 5. Esfera con ojos que parpadean, piensan y sonríen. */
export function Carita({ estado, size }: Props) {
  const id = useId();
  return (
    <svg viewBox="0 0 100 100" width={size} height={size} aria-hidden>
      <defs>
        <radialGradient id={id} cx="0.35" cy="0.3">
          <stop offset="0" stopColor="#FFD199" />
          <stop offset="0.6" stopColor="#FF8000" />
          <stop offset="1" stopColor="#D95F00" />
        </radialGradient>
      </defs>
      <circle cx={50} cy={50} r={46} fill={`url(#${id})`} />
      <g className={estado === 'pensando' ? 'cira-mirar' : ''}>
        {estado === 'exito' ? (
          <g stroke="#fff" strokeWidth={5} strokeLinecap="round" fill="none">
            <path d="M29 50 q8 -11 16 0" />
            <path d="M55 50 q8 -11 16 0" />
          </g>
        ) : estado === 'error' ? (
          <g stroke="#fff" strokeWidth={4.5} strokeLinecap="round">
            <path d="M31 40 l11 11 M42 40 l-11 11" />
            <path d="M58 40 l11 11 M69 40 l-11 11" />
          </g>
        ) : (
          <g fill="#fff">
            <ellipse cx={37} cy={46} rx={5.5} ry={8} className="cira-parpadeo" />
            <ellipse cx={63} cy={46} rx={5.5} ry={8} className="cira-parpadeo" />
          </g>
        )}
      </g>
    </svg>
  );
}

const TRAZOS = {
  curva: 'M74 26 A34 34 0 1 0 74 74',
  // Media hexágono: la C con lados rectos.
  hexagonal: 'M76 20 L36 20 L16 50 L36 80 L76 80',
  // Punta de flecha: dos lados que se juntan a la izquierda.
  triangular: 'M80 18 L18 50 L80 82',
};

/** 6. Monograma "C" que se dibuja y se recorre al pensar. */
export function Monograma({ estado, size, forma = 'curva' }: Props & { forma?: keyof typeof TRAZOS }) {
  const id = useId();
  const pensando = estado === 'pensando';
  const trazo = TRAZOS[forma];
  const angular = forma !== 'curva';
  return (
    <svg key={estado} viewBox="0 0 100 100" width={size} height={size} aria-hidden>
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#FFC266" />
          <stop offset="0.5" stopColor="#FF8000" />
          <stop offset="1" stopColor="#E65C00" />
        </linearGradient>
      </defs>
      <path d={trazo} fill="none" stroke="#FF8000" strokeOpacity={0.15} strokeWidth={12} strokeLinecap={angular ? 'square' : 'round'} strokeLinejoin="miter" />
      <path
        d={trazo}
        fill="none"
        stroke={`url(#${id})`}
        strokeWidth={12}
        strokeLinecap={angular ? 'square' : 'round'}
        strokeLinejoin="miter"
        pathLength={1}
        strokeDasharray={pensando ? '0.3 0.7' : '1 1'}
        className={pensando ? 'cira-recorrer' : 'cira-dibujar'}
      />
      <circle cx={forma === 'triangular' ? 56 : 50} cy={50} r={7} fill="#FF8000" className={pensando ? 'animate-pulse' : ''} />
    </svg>
  );
}

export const MonogramaHexagonal = (p: Props) => <Monograma {...p} forma="hexagonal" />;
export const MonogramaTriangular = (p: Props) => <Monograma {...p} forma="triangular" />;

/** 7. La gota líquida con la C angular en blanco adentro. */
export function GotaConC({ estado, size }: Props) {
  const pensando = estado === 'pensando';
  const trazo = 'M66 30 L42 30 L30 50 L42 70 L66 70';
  return (
    <span className="relative inline-flex" style={caja(size)}>
      <Gota estado={estado} size={size} />
      <svg key={estado} viewBox="0 0 100 100" width={size} height={size} className="absolute inset-0" aria-hidden>
        <path d={trazo} fill="none" stroke="#fff" strokeOpacity={0.3} strokeWidth={8} strokeLinecap="square" />
        <path
          d={trazo}
          fill="none"
          stroke="#fff"
          strokeWidth={8}
          strokeLinecap="square"
          pathLength={1}
          strokeDasharray={pensando ? '0.3 0.7' : '1 1'}
          className={pensando ? 'cira-recorrer' : 'cira-dibujar'}
        />
      </svg>
    </span>
  );
}

// Triángulo equilátero (lado ≈ 65) en dos orientaciones, abierto como una C.
const TRIANGULOS = {
  // Punta a la izquierda, abierto en el lado derecho.
  izquierda: { trazo: 'M74 36 L74 17.7 L18 50 L74 82.3 L74 64', punto: [55.3, 50], union: 'miter' },
  // Punta hacia arriba, abierto en el lado derecho.
  arriba: { trazo: 'M63 36.5 L50 14 L14 76.4 L86 76.4 L73 53.9', punto: [50, 55.6], union: 'miter' },
  // Punta a la izquierda con esquinas redondeadas.
  suave: { trazo: 'M74 36 L74 17.7 L18 50 L74 82.3 L74 64', punto: [55.3, 50], union: 'round' },
  // Tres trazos separados en las esquinas.
  trazos: {
    trazo: 'M26.4 45.2 L65.6 22.5 M74 30 L74 70 M65.6 77.5 L26.4 54.8',
    punto: [55.3, 50],
    union: 'miter',
  },
} as const;

/** 8. Triángulo equilátero abierto como una C. */
export function Triangulo({ estado, size, variante = 'izquierda' }: Props & { variante?: keyof typeof TRIANGULOS }) {
  const id = useId();
  const pensando = estado === 'pensando';
  const { trazo, punto, union } = TRIANGULOS[variante];
  const extremo = union === 'round' ? 'round' : 'square';
  return (
    <svg key={estado} viewBox="0 0 100 100" width={size} height={size} aria-hidden>
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#FFC266" />
          <stop offset="0.5" stopColor="#FF8000" />
          <stop offset="1" stopColor="#E65C00" />
        </linearGradient>
      </defs>
      <path d={trazo} fill="none" stroke="#FF8000" strokeOpacity={0.15} strokeWidth={11} strokeLinecap={extremo} strokeLinejoin={union} />
      <path
        d={trazo}
        fill="none"
        stroke={`url(#${id})`}
        strokeWidth={11}
        strokeLinecap={extremo}
        strokeLinejoin={union}
        pathLength={1}
        strokeDasharray={pensando ? '0.3 0.7' : '1 1'}
        className={pensando ? 'cira-recorrer' : 'cira-dibujar'}
      />
      <circle cx={punto[0]} cy={punto[1]} r={6.5} fill="#FF8000" className={pensando ? 'animate-pulse' : ''} />
    </svg>
  );
}

export const TrianguloArriba = (p: Props) => <Triangulo {...p} variante="arriba" />;
export const TrianguloSuave = (p: Props) => <Triangulo {...p} variante="suave" />;
export const TrianguloTrazos = (p: Props) => <Triangulo {...p} variante="trazos" />;

/** 9. La gota líquida con el triángulo en blanco adentro. */
export function GotaConTriangulo({ estado, size }: Props) {
  const pensando = estado === 'pensando';
  const trazo = 'M65 41 L65 30 L32 50 L65 70 L65 59';
  return (
    <span className="relative inline-flex" style={caja(size)}>
      <Gota estado={estado} size={size} />
      <svg key={estado} viewBox="0 0 100 100" width={size} height={size} className="absolute inset-0" aria-hidden>
        <path d={trazo} fill="none" stroke="#fff" strokeOpacity={0.3} strokeWidth={7} strokeLinecap="square" strokeLinejoin="miter" />
        <path
          d={trazo}
          fill="none"
          stroke="#fff"
          strokeWidth={7}
          strokeLinecap="square"
          strokeLinejoin="miter"
          pathLength={1}
          strokeDasharray={pensando ? '0.3 0.7' : '1 1'}
          className={pensando ? 'cira-recorrer' : 'cira-dibujar'}
        />
      </svg>
    </span>
  );
}

// ============================================================
// TRANSFORMACIONES (morphing): todas las formas se describen con los mismos 72 puntos
// alrededor del centro, así el navegador puede interpolar de una a otra con clip-path.
// ============================================================

const PUNTOS = 72;
type FormaMorph = 'circulo' | 'gota' | 'triangulo' | 'hexagono';

function radio(forma: FormaMorph, angulo: number, fase: number): number {
  const R = 46;
  if (forma === 'circulo') return R * 0.92;
  if (forma === 'gota') return R * (0.86 + 0.07 * Math.sin(3 * angulo + fase) + 0.04 * Math.sin(5 * angulo - fase * 1.3));
  const lados = forma === 'triangulo' ? 3 : 6;
  const sector = (2 * Math.PI) / lados;
  // Polígono regular con un vértice apuntando a la izquierda.
  const relativo = ((angulo - Math.PI) % sector + sector) % sector - sector / 2;
  return (R * Math.cos(Math.PI / lados)) / Math.cos(relativo);
}

function poligono(forma: FormaMorph, fase = 0): string {
  const puntos = Array.from({ length: PUNTOS }, (_, i) => {
    const angulo = (i / PUNTOS) * 2 * Math.PI;
    const r = radio(forma, angulo, fase);
    return `${(50 + r * Math.cos(angulo)).toFixed(2)}% ${(50 + r * Math.sin(angulo)).toFixed(2)}%`;
  });
  return `polygon(${puntos.join(', ')})`;
}

function FormaQueCambia({ forma, fase = 0, size, girar = false, tinte }: {
  forma: FormaMorph; fase?: number; size: number; girar?: boolean; tinte?: 'exito';
}) {
  const relleno = tinte === 'exito'
    ? 'bg-linear-to-br from-emerald-300 via-emerald-500 to-emerald-700'
    : 'bg-linear-to-br from-[#FFC266] via-[#FF8000] to-[#E65C00]';
  return (
    <span className={`relative inline-flex ${girar ? 'animate-[spin_3s_linear_infinite] motion-reduce:animate-none' : ''}`} style={caja(size)}>
      <span
        className={`absolute inset-0 ${relleno} transition-[clip-path,background-color] duration-700 ease-[cubic-bezier(0.65,0,0.35,1)]`}
        style={{ clipPath: poligono(forma, fase) }}
      />
    </span>
  );
}

/** Fase que avanza sola, para que la gota ondule mientras está en reposo. */
function useFase(activa: boolean, cadaMs = 1600): number {
  const [fase, setFase] = useState(0);
  useEffect(() => {
    if (!activa) return;
    const reloj = window.setInterval(() => setFase((f) => f + 1.3), cadaMs);
    return () => window.clearInterval(reloj);
  }, [activa, cadaMs]);
  return fase;
}

/** 10. Cambia de forma según el estado: gota en reposo, triángulo girando al pensar, círculo verde al registrar. */
export function Transformacion({ estado, size }: Props) {
  const fase = useFase(estado === 'reposo');
  const forma: FormaMorph = estado === 'pensando' ? 'triangulo' : estado === 'exito' ? 'circulo' : 'gota';
  return (
    <FormaQueCambia forma={forma} fase={fase} size={size} girar={estado === 'pensando'} tinte={estado === 'exito' ? 'exito' : undefined} />
  );
}

/** 11. Ciclo continuo: gota → triángulo → hexágono → círculo. */
export function Ciclo({ size }: Props) {
  const orden: FormaMorph[] = ['gota', 'triangulo', 'hexagono', 'circulo'];
  const [paso, setPaso] = useState(0);
  useEffect(() => {
    const reloj = window.setInterval(() => setPaso((p) => p + 1), 1800);
    return () => window.clearInterval(reloj);
  }, []);
  return <FormaQueCambia forma={orden[paso % orden.length]} fase={paso} size={size} />;
}

// ============================================================
// VARIACIONES DEL TRIÁNGULO SUAVE (8c)
// Triángulo equilátero con la punta a la izquierda: A(18,50), B(74,17.7), C(74,82.3); centro (55.3,50).
// ============================================================

type ConfigSuave = {
  trazo: string;
  grosor?: number;
  /** Centro del punto, o null para no dibujarlo. */
  punto?: [number, number] | null;
  /** El punto es un triangulito redondeado en lugar de un círculo. */
  puntoTriangular?: boolean;
  /** Segundo triángulo más chico adentro. */
  eco?: string;
  /** Resplandor naranja detrás del trazo. */
  brillo?: boolean;
  /** Al pensar gira en lugar de recorrerse con un trazo de luz. */
  girar?: boolean;
};

const SUAVE_BASE = 'M74 36 L74 17.7 L18 50 L74 82.3 L74 64';

function TrianguloSuaveVariante({ estado, size, cfg }: Props & { cfg: ConfigSuave }) {
  const id = useId();
  const pensando = estado === 'pensando';
  const { trazo, grosor = 11, punto = [55.3, 50], puntoTriangular, eco, brillo, girar } = cfg;
  const recorre = pensando && !girar;
  const linea = {
    fill: 'none', strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, pathLength: 1,
    strokeDasharray: recorre ? '0.3 0.7' : '1 1', className: recorre ? 'cira-recorrer' : 'cira-dibujar',
  };
  return (
    <svg
      key={estado}
      viewBox="0 0 100 100"
      width={size}
      height={size}
      aria-hidden
      className={pensando && girar ? 'animate-[spin_2.4s_linear_infinite] motion-reduce:animate-none' : ''}
      style={{ transformOrigin: '55.3% 50%' }}
    >
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#FFC266" />
          <stop offset="0.5" stopColor="#FF8000" />
          <stop offset="1" stopColor="#E65C00" />
        </linearGradient>
        {brillo && (
          <filter id={`${id}-brillo`} x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="4" />
          </filter>
        )}
      </defs>
      {brillo && (
        <path d={trazo} fill="none" stroke="#FF8000" strokeOpacity={pensando ? 0.8 : 0.5} strokeWidth={grosor + 4}
          strokeLinecap="round" strokeLinejoin="round" filter={`url(#${id}-brillo)`} className={pensando ? 'animate-pulse' : ''} />
      )}
      <path d={trazo} fill="none" stroke="#FF8000" strokeOpacity={0.15} strokeWidth={grosor} strokeLinecap="round" strokeLinejoin="round" />
      <path d={trazo} stroke={`url(#${id})`} strokeWidth={grosor} {...linea} />
      {eco && (
        <path d={eco} stroke="#FF8000" strokeOpacity={0.55} strokeWidth={grosor * 0.55} {...linea}
          style={{ animationDelay: recorre ? '0.3s' : '0.25s' }} />
      )}
      {punto && (puntoTriangular ? (
        <polygon
          points={`${punto[0] + 3.4},${punto[1] - 5.8} ${punto[0] - 6.7},${punto[1]} ${punto[0] + 3.4},${punto[1] + 5.8}`}
          fill="#FF8000" stroke="#FF8000" strokeWidth={4} strokeLinejoin="round"
          className={pensando ? 'animate-pulse' : ''}
        />
      ) : (
        <circle cx={punto[0]} cy={punto[1]} r={6.5} fill="#FF8000" className={pensando ? 'animate-pulse' : ''} />
      ))}
    </svg>
  );
}

export const SuaveGrueso = (p: Props) => <TrianguloSuaveVariante {...p} cfg={{ trazo: SUAVE_BASE, grosor: 16, punto: null }} />;
export const SuaveAbierto = (p: Props) => <TrianguloSuaveVariante {...p} cfg={{ trazo: 'M74 28 L74 17.7 L18 50 L74 82.3 L74 72' }} />;
export const SuaveVertice = (p: Props) => <TrianguloSuaveVariante {...p} cfg={{ trazo: 'M74 70 L74 17.7 L18 50 L62.8 75.8', punto: [53, 50] }} />;
export const SuaveArriba = (p: Props) => <TrianguloSuaveVariante {...p} cfg={{ trazo: 'M63 36.5 L50 14 L14 76.4 L86 76.4 L73 53.9', punto: [50, 55.6] }} />;
export const SuaveEco = (p: Props) => <TrianguloSuaveVariante {...p} cfg={{ trazo: SUAVE_BASE, punto: null, eco: 'M65.6 42.3 L65.6 32.2 L34.8 50 L65.6 67.8 L65.6 57.7' }} />;
export const SuavePuntoTriangular = (p: Props) => <TrianguloSuaveVariante {...p} cfg={{ trazo: SUAVE_BASE, puntoTriangular: true }} />;
export const SuaveBrillo = (p: Props) => <TrianguloSuaveVariante {...p} cfg={{ trazo: SUAVE_BASE, brillo: true }} />;
export const SuaveGira = (p: Props) => <TrianguloSuaveVariante {...p} cfg={{ trazo: SUAVE_BASE, girar: true, brillo: true }} />;

// ============================================================
// BRAZO ROBÓTICO
// Cada articulación es un grupo que gira alrededor de su eje (en unidades del viewBox).
// ============================================================

type Geometria = {
  base: { x: number; y: number; w: number; h: number };
  hombro: [number, number];
  codo: [number, number];
  muneca: [number, number];
  /** Ángulo (grados) hacia donde apunta la pinza. */
  direccion: number;
};

const INDUSTRIAL: Geometria = { base: { x: 24, y: 80, w: 36, h: 8 }, hombro: [42, 74], codo: [56, 36], muneca: [84, 46], direccion: 90 };
const EN_C: Geometria = { base: { x: 58, y: 84, w: 26, h: 7 }, hombro: [71, 80], codo: [24, 52], muneca: [62, 22], direccion: 0 };

function giro(clase: string, [x, y]: [number, number]) {
  return { className: `cira-articulacion ${clase}`, style: { transformOrigin: `${x}px ${y}px` } };
}

function Brazo({ estado, size, geo, grosor = 9, conTriangulo = false, lineal = false }: Props & {
  geo: Geometria; grosor?: number; conTriangulo?: boolean; lineal?: boolean;
}) {
  const id = useId();
  const pensando = estado === 'pensando';
  const hombro = pensando ? 'cira-brazo-trabajar' : estado === 'exito' ? 'cira-brazo-asentir' : 'cira-brazo-mecer';
  const codo = pensando ? 'cira-brazo-trabajar-2' : estado === 'reposo' ? 'cira-brazo-mecer-2' : '';
  const [mx, my] = geo.muneca;
  const rad = (geo.direccion * Math.PI) / 180;
  const dedo = (abre: number) => {
    const a = rad + abre;
    return `M${mx} ${my} l${(9 * Math.cos(a)).toFixed(1)} ${(9 * Math.sin(a)).toFixed(1)}`;
  };
  const punta: [number, number] = [mx + 13 * Math.cos(rad), my + 13 * Math.sin(rad)];
  const color = `url(#${id})`;
  const linea = { stroke: color, strokeWidth: grosor, strokeLinecap: 'round' as const, fill: 'none' };
  const articulacion = (x: number, y: number, r: number) =>
    lineal ? <circle cx={x} cy={y} r={r * 0.55} fill="#FF8000" /> : (
      <>
        <circle cx={x} cy={y} r={r} fill="#FF8000" />
        <circle cx={x} cy={y} r={r * 0.4} fill="#fff" />
      </>
    );
  return (
    <svg key={estado} viewBox="0 0 100 100" width={size} height={size} aria-hidden>
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#FFB347" />
          <stop offset="0.5" stopColor="#FF8000" />
          <stop offset="1" stopColor="#E65C00" />
        </linearGradient>
      </defs>
      {lineal ? (
        <path d={`M${geo.base.x} ${geo.base.y + geo.base.h / 2} h${geo.base.w}`} {...linea} />
      ) : (
        <rect x={geo.base.x} y={geo.base.y} width={geo.base.w} height={geo.base.h} rx={3} fill="#E65C00" />
      )}
      <g {...giro(hombro, geo.hombro)}>
        <path d={`M${geo.hombro[0]} ${geo.hombro[1]} L${geo.codo[0]} ${geo.codo[1]}`} {...linea} />
        <g {...giro(codo, geo.codo)}>
          <path d={`M${geo.codo[0]} ${geo.codo[1]} L${mx} ${my}`} {...linea} />
          <g strokeWidth={grosor * 0.6} stroke="#FF8000" strokeLinecap="round" fill="none">
            <path d={dedo(-0.55)} {...giro(pensando ? 'cira-pinza-a' : '', geo.muneca)} />
            <path d={dedo(0.55)} {...giro(pensando ? 'cira-pinza-b' : '', geo.muneca)} />
          </g>
          {conTriangulo && (
            <polygon
              points={`${punta[0] - 3.4},${punta[1] - 5.8} ${punta[0] + 6.7},${punta[1]} ${punta[0] - 3.4},${punta[1] + 5.8}`}
              transform={`rotate(${geo.direccion} ${punta[0]} ${punta[1]})`}
              fill="#FF8000" stroke="#FF8000" strokeWidth={3} strokeLinejoin="round"
              className={estado === 'exito' ? 'animate-pulse' : ''}
            />
          )}
          {articulacion(mx, my, grosor * 0.55)}
        </g>
        {articulacion(geo.codo[0], geo.codo[1], grosor * 0.7)}
      </g>
      {articulacion(geo.hombro[0], geo.hombro[1], grosor * 0.8)}
    </svg>
  );
}

/** R1. Brazo industrial: base, dos tramos y pinza. */
export const BrazoIndustrial = (p: Props) => <Brazo {...p} geo={INDUSTRIAL} />;
/** R2. El mismo brazo sosteniendo el triangulito del logo actual. */
export const BrazoConTriangulo = (p: Props) => <Brazo {...p} geo={INDUSTRIAL} conTriangulo />;
/** R3. Brazo de línea fina, tipo ícono. */
export const BrazoLineal = (p: Props) => <Brazo {...p} geo={INDUSTRIAL} grosor={6} lineal />;
/** R4. Brazo que dibuja una C con su silueta. */
export const BrazoEnC = (p: Props) => <Brazo {...p} geo={EN_C} grosor={10} />;
