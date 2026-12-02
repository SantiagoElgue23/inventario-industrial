// Página temporal para elegir la figura de CIRA. Se quita una vez elegida.
import { useRef, useState, type ReactNode } from 'react';
import CiraLogo from '../components/assistant/CiraLogo';
import {
  Caja, Carita, Gota, GotaConC, GotaConTriangulo, Marco, Monograma, MonogramaHexagonal, MonogramaTriangular, Ondas, Orbitas,
  Triangulo, TrianguloArriba, TrianguloSuave, TrianguloTrazos, Transformacion, Ciclo,
  SuaveGrueso, SuaveAbierto, SuaveVertice, SuaveArriba, SuaveEco, SuavePuntoTriangular, SuaveBrillo, SuaveGira,
  BrazoIndustrial, BrazoConTriangulo, BrazoLineal, BrazoEnC, type EstadoFigura,
} from '../components/assistant/CiraFiguras';

const ESTADOS: { valor: EstadoFigura; etiqueta: string }[] = [
  { valor: 'reposo', etiqueta: 'Reposo' },
  { valor: 'pensando', etiqueta: 'Pensando' },
  { valor: 'exito', etiqueta: 'Cambios aplicados' },
  { valor: 'error', etiqueta: 'Error' },
];

type Figura = { nombre: string; descripcion: string; Componente: (p: { estado: EstadoFigura; size: number }) => ReactNode };

const FIGURAS: Figura[] = [
  { nombre: 'R1. Brazo industrial', descripcion: 'Base, dos tramos articulados y pinza; se mece en reposo y trabaja al pensar.', Componente: BrazoIndustrial },
  { nombre: 'R2. Brazo con triángulo', descripcion: 'El brazo sostiene el triangulito del logo actual.', Componente: BrazoConTriangulo },
  { nombre: 'R3. Brazo de línea', descripcion: 'Trazo fino y articulaciones como puntos, tipo ícono.', Componente: BrazoLineal },
  { nombre: 'R4. Brazo en C', descripcion: 'La silueta del brazo forma una C angular, como un triángulo abierto.', Componente: BrazoEnC },
  {
    nombre: 'Actual: triángulo (8c·6 invertido)',
    descripcion: 'La que está hoy en CIRA, como referencia.',
    Componente: ({ estado, size }) => (
      <CiraLogo size={size} activa={estado === 'pensando'} respira />
    ),
  },
  { nombre: '1. Gota líquida', descripcion: 'Cambia de forma despacio; al pensar se agita y al registrar se aplasta y rebota.', Componente: Gota },
  { nombre: '2. Caja', descripcion: 'Flota en reposo; al pensar se abre la tapa y salen chispas; al registrar se cierra.', Componente: Caja },
  { nombre: '3. Órbitas', descripcion: 'Núcleo con partículas en órbita que aceleran al pensar.', Componente: Orbitas },
  { nombre: '4. Ondas', descripcion: 'Barras que se mueven suave y "hablan" al pensar.', Componente: Ondas },
  { nombre: '5. Carita', descripcion: 'Parpadea, mira hacia arriba al pensar y sonríe al registrar.', Componente: Carita },
  { nombre: '6. Monograma C', descripcion: 'La C de CIRA se dibuja; al pensar un trazo la recorre.', Componente: Monograma },
  { nombre: '6b. C hexagonal', descripcion: 'La C con lados rectos, como medio hexágono.', Componente: MonogramaHexagonal },
  { nombre: '6c. C triangular', descripcion: 'Dos lados que se juntan en punta a la izquierda.', Componente: MonogramaTriangular },
  { nombre: '7. Gota con C', descripcion: 'La gota líquida con la C hexagonal en blanco adentro.', Componente: GotaConC },
  { nombre: '8a. Triángulo', descripcion: 'Equilátero con la punta a la izquierda, abierto a la derecha como una C.', Componente: Triangulo },
  { nombre: '8b. Triángulo hacia arriba', descripcion: 'Equilátero con la punta arriba, abierto en el lado derecho.', Componente: TrianguloArriba },
  { nombre: '8c. Triángulo suave', descripcion: 'Como el 8a, con las esquinas redondeadas.', Componente: TrianguloSuave },
  { nombre: '8c·1. Suave grueso', descripcion: 'Trazo más grueso y sin punto: más simple y se ve mejor en chico.', Componente: SuaveGrueso },
  { nombre: '8c·2. Suave más abierto', descripcion: 'La abertura de la derecha es más grande: se lee más como C.', Componente: SuaveAbierto },
  { nombre: '8c·3. Abierto en la esquina', descripcion: 'La abertura está en la esquina de abajo a la derecha.', Componente: SuaveVertice },
  { nombre: '8c·4. Suave hacia arriba', descripcion: 'La punta mira arriba, con esquinas redondeadas.', Componente: SuaveArriba },
  { nombre: '8c·5. Eco', descripcion: 'Un segundo triángulo más chico adentro, como un eco.', Componente: SuaveEco },
  { nombre: '8c·6. Punto triangular', descripcion: 'El punto del centro es un triangulito redondeado.', Componente: SuavePuntoTriangular },
  { nombre: '8c·7. Con brillo', descripcion: 'Resplandor naranja detrás del trazo, que late al pensar.', Componente: SuaveBrillo },
  { nombre: '8c·8. Gira al pensar', descripcion: 'Con brillo; al pensar el triángulo gira en lugar de recorrerse.', Componente: SuaveGira },
  { nombre: '8d. Tres trazos', descripcion: 'El triángulo formado por tres trazos separados en las esquinas.', Componente: TrianguloTrazos },
  { nombre: '9. Gota con triángulo', descripcion: 'La gota líquida con el triángulo abierto en blanco adentro.', Componente: GotaConTriangulo },
  { nombre: '10. Transformación por estado', descripcion: 'Gota en reposo; se convierte en triángulo que gira al pensar y en círculo verde al registrar.', Componente: Transformacion },
  { nombre: '11. Ciclo de formas', descripcion: 'Pasa sola de gota a triángulo, hexágono y círculo, para ver la transición.', Componente: Ciclo },
];

export default function CiraFigurasPage() {
  const [estado, setEstado] = useState<EstadoFigura>('reposo');
  const [vez, setVez] = useState(0);
  const temporizador = useRef<number | undefined>(undefined);

  function elegir(valor: EstadoFigura) {
    window.clearTimeout(temporizador.current);
    setEstado(valor);
    setVez((v) => v + 1);
    // Éxito y error son momentáneos: después de verlos vuelve al reposo.
    if (valor === 'exito' || valor === 'error') {
      temporizador.current = window.setTimeout(() => setEstado('reposo'), 1800);
    }
  }

  return (
    <div className="mx-auto max-w-5xl p-4 sm:p-6">
      <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-100">Figuras para CIRA</h1>
      <div className="mt-4 flex flex-wrap gap-2">
        {ESTADOS.map((e) => (
          <button
            key={e.valor}
            type="button"
            onClick={() => elegir(e.valor)}
            className={`rounded-lg border px-3.5 py-2 text-sm font-semibold ${
              estado === e.valor
                ? 'border-[#FF8000] bg-[#FF8000] text-white'
                : 'border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800'
            }`}
          >
            {e.etiqueta}
          </button>
        ))}
      </div>

      <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {FIGURAS.map(({ nombre, descripcion, Componente }) => (
          <article key={nombre} className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-5">
            <div className="flex h-36 items-center justify-center">
              <Marco key={vez} estado={estado} size={96}>
                <Componente estado={estado} size={96} />
              </Marco>
            </div>
            <div className="mt-3 flex items-center gap-3 border-t border-slate-100 dark:border-slate-800 pt-3">
              <Componente estado={estado} size={26} />
              <div className="min-w-0">
                <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">{nombre}</h2>
                <p className="text-xs text-slate-500 dark:text-slate-400">{descripcion}</p>
              </div>
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}
