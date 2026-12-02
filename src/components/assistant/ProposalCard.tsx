import { useEffect, useState } from 'react';
import { Check, ClipboardList, LoaderCircle, Pencil, X } from 'lucide-react';
import ProposalEditor from './ProposalEditor';
import { cancelarPropuestaAsistente, confirmarPropuestaAsistente } from '../../services/inventoryService';
import type { PropuestaAsistente } from '../../types/inventory';

type Props = {
  propuesta: PropuestaAsistente;
  onCambio: (propuesta: PropuestaAsistente) => void;
  onError?: () => void;
};

const ENCABEZADO = {
  pending: 'Cambios para confirmar',
  applied: 'Cambios registrados',
  cancelled: 'Cambios cancelados',
  replaced: 'Reemplazada por una propuesta más nueva',
} as const;

const reducirMovimiento = () =>
  typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

/** Número que avanza desde el saldo anterior hasta el nuevo. */
function Contador({ desde, hasta }: { desde: string; hasta: string }) {
  const inicio = Number(desde);
  const fin = Number(hasta);
  const decimales = hasta.includes('.') ? hasta.split('.')[1].length : 0;
  const [valor, setValor] = useState(() => (reducirMovimiento() ? fin : inicio));

  useEffect(() => {
    if (reducirMovimiento()) return;
    const comienzo = performance.now();
    let cuadro = 0;
    const paso = (ahora: number) => {
      const avance = Math.min(1, (ahora - comienzo) / 800);
      setValor(inicio + (fin - inicio) * (1 - (1 - avance) ** 3));
      if (avance < 1) cuadro = requestAnimationFrame(paso);
    };
    cuadro = requestAnimationFrame(paso);
    return () => cancelAnimationFrame(cuadro);
  }, [inicio, fin]);

  return <span className="font-semibold text-emerald-700 dark:text-emerald-300">{valor.toFixed(decimales)}</span>;
}

/** En "A3: 5 → 2 · D1: 0 → 3" anima cada saldo nuevo. */
function DetalleAnimado({ detalle }: { detalle: string }) {
  const partes = detalle.split(/(\d+(?:\.\d+)?) → (\d+(?:\.\d+)?)/);
  return (
    <>
      {partes.map((parte, indice) => {
        if (indice % 3 === 0) return <span key={indice}>{parte}</span>;
        if (indice % 3 === 1) return <span key={indice}>{parte} → </span>;
        return <Contador key={indice} desde={partes[indice - 1]} hasta={parte} />;
      })}
    </>
  );
}

/** Círculo con tilde que se dibuja al registrar los cambios. */
function TildeAnimado({ animar }: { animar: boolean }) {
  const trazo = animar ? 'cira-trazo' : '';
  return (
    <svg width={16} height={16} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.5} strokeLinecap="round" strokeLinejoin="round" className="text-emerald-600 dark:text-emerald-400" aria-hidden>
      <circle cx={12} cy={12} r={10} pathLength={1} strokeDasharray={1} className={trazo} />
      <path d="m8 12.5 2.8 2.8L16.5 9" pathLength={1} strokeDasharray={1} className={trazo} style={animar ? { animationDelay: '0.35s' } : undefined} />
    </svg>
  );
}

/** Tarjeta con los cambios que preparó CIRA: no se aplica nada hasta que la persona confirma. */
export default function ProposalCard({ propuesta, onCambio, onError }: Props) {
  const [procesando, setProcesando] = useState<'confirmar' | 'cancelar' | null>(null);
  const [error, setError] = useState('');
  // Solo se anima la tarjeta que se acaba de confirmar, no las que ya venían aplicadas al abrir la conversación.
  const [recienAplicada, setRecienAplicada] = useState(false);
  const [editando, setEditando] = useState(false);
  const pendiente = propuesta.estado === 'pending';
  const aplicada = propuesta.estado === 'applied';
  const cantidad = propuesta.cambios.length;

  async function resolver(accion: 'confirmar' | 'cancelar') {
    setProcesando(accion);
    setError('');
    try {
      const actualizada = accion === 'confirmar'
        ? await confirmarPropuestaAsistente(propuesta.id)
        : await cancelarPropuestaAsistente(propuesta.id);
      setRecienAplicada(actualizada.estado === 'applied');
      onCambio(actualizada);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo completar la operación.');
      onError?.();
    } finally {
      setProcesando(null);
    }
  }

  const estilo = pendiente
    ? 'border-[#FF8000]/40 bg-white dark:bg-slate-900 shadow-sm shadow-[#FF8000]/10 dark:shadow-none'
    : aplicada
      ? 'border-emerald-200 dark:border-emerald-900 bg-emerald-50/60 dark:bg-emerald-950/30'
      : 'border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900/60 opacity-70';

  return (
    <div className={`cira-aparecer w-full rounded-xl border transition-colors duration-500 ${editando ? 'max-w-xl' : 'max-w-md'} ${estilo}`}>
      <div className="flex items-center gap-2 border-b border-inherit px-4 py-2.5 text-sm font-semibold">
        {aplicada ? (
          <TildeAnimado animar={recienAplicada} />
        ) : (
          <ClipboardList size={16} className={pendiente ? 'text-[#FF8000]' : 'text-slate-400'} />
        )}
        <span className={aplicada ? 'text-emerald-800 dark:text-emerald-200' : 'text-slate-800 dark:text-slate-100'}>
          {editando ? 'Completá o corregí los datos' : ENCABEZADO[propuesta.estado]}
        </span>
      </div>

      {editando ? (
        <ProposalEditor
          propuesta={propuesta}
          onGuardada={(actualizada) => { setEditando(false); onCambio(actualizada); }}
          onDescartar={() => setEditando(false)}
        />
      ) : (
      <>
      <ul className="divide-y divide-slate-100 dark:divide-slate-800 px-4">
        {propuesta.cambios.map((cambio, indice) => (
          <li key={indice} className="py-2.5">
            <p className={`text-sm font-medium text-slate-800 dark:text-slate-100 ${propuesta.estado === 'cancelled' ? 'line-through' : ''}`}>
              {cambio.titulo}
            </p>
            <p className="mt-0.5 text-xs tabular-nums text-slate-500 dark:text-slate-400">
              {recienAplicada ? <DetalleAnimado detalle={cambio.detalle} /> : cambio.detalle}
            </p>
            {pendiente && cambio.faltan.length > 0 && (
              <p className="mt-1.5 inline-flex rounded-md bg-amber-50 dark:bg-amber-950/60 px-2 py-0.5 text-xs font-medium text-amber-800 dark:text-amber-200">
                Falta completar: {cambio.faltan.join(', ')}
              </p>
            )}
          </li>
        ))}
      </ul>

      {propuesta.nota && (
        <p className="px-4 pb-2 text-xs text-slate-500 dark:text-slate-400">Nota: {propuesta.nota}</p>
      )}

      {pendiente && (
        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-100 dark:border-slate-800 px-4 py-3">
          {error && <p className="mr-auto text-xs text-red-600 dark:text-red-400">{error}</p>}
          {propuesta.completa && (
            <button
              type="button"
              onClick={() => { setError(''); setEditando(true); }}
              disabled={procesando !== null}
              aria-label="Editar los cambios"
              title="Editar"
              className="mr-auto rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-50"
            >
              <Pencil size={16} />
            </button>
          )}
          <button
            type="button"
            onClick={() => void resolver('cancelar')}
            disabled={procesando !== null}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 dark:border-slate-600 px-3 py-1.5 text-sm font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 disabled:opacity-50"
          >
            {procesando === 'cancelar' ? <LoaderCircle size={15} className="animate-spin" /> : <X size={15} />}
            Cancelar
          </button>
          {propuesta.completa ? (
            <button
              type="button"
              onClick={() => void resolver('confirmar')}
              disabled={procesando !== null}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#FF8000] px-3 py-1.5 text-sm font-semibold text-white hover:bg-[#E67300] disabled:opacity-50"
            >
              {procesando === 'confirmar' ? <LoaderCircle size={15} className="animate-spin" /> : <Check size={15} />}
              {cantidad === 1 ? 'Confirmar' : `Confirmar ${cantidad} cambios`}
            </button>
          ) : (
            <button
              type="button"
              onClick={() => { setError(''); setEditando(true); }}
              disabled={procesando !== null}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#FF8000] px-3 py-1.5 text-sm font-semibold text-white hover:bg-[#E67300] disabled:opacity-50"
            >
              <Pencil size={15} />Completar
            </button>
          )}
        </div>
      )}
      </>
      )}
    </div>
  );
}
