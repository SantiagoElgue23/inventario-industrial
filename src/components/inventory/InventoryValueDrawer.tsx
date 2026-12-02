import { useCallback, useEffect, useState } from 'react';
import { Info, LoaderCircle, X } from 'lucide-react';
import { obtenerValorInventario } from '../../services/inventoryService';
import { useLoadEffect } from '../../hooks/useLoadEffect';
import type { ValorInventario } from '../../types/inventory';

type Props = { onClose: () => void };

const formato = new Intl.NumberFormat('es-PY', { maximumFractionDigits: 2 });
const monto = (valor: string) => formato.format(Number(valor));
const porcentaje = (valor: number) =>
  valor >= 10 ? `${Math.round(valor)} %` : `${valor.toLocaleString('es-PY', { maximumFractionDigits: 1 })} %`;

/** Panel con el valor de lo que está en depósito: total y reparto por categoría. */
export default function InventoryValueDrawer({ onClose }: Props) {
  const [datos, setDatos] = useState<ValorInventario | null>(null);
  const [error, setError] = useState('');
  const [monedaElegida, setMonedaElegida] = useState<string | null>(null);

  const cargar = useCallback(async () => {
    try {
      setDatos(await obtenerValorInventario());
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo calcular el valor del inventario.');
    }
  }, []);
  useLoadEffect(cargar);

  useEffect(() => {
    const alPresionar = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose(); };
    window.addEventListener('keydown', alPresionar);
    return () => window.removeEventListener('keydown', alPresionar);
  }, [onClose]);

  const actual = datos?.monedas.find((m) => m.moneda === monedaElegida) ?? datos?.monedas[0];
  const sinValor = datos ? datos.sin_valor.articulos + datos.sin_valor.unidades : 0;
  const mayor = actual ? Number(actual.categorias[0]?.total_value ?? 0) : 0;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-950/40">
      <button type="button" className="absolute inset-0 cursor-pointer" aria-label="Cerrar" onClick={onClose} />
      <aside role="dialog" aria-modal="true" aria-label="Valor del inventario" className="relative z-10 h-full w-full max-w-lg overflow-y-auto bg-white dark:bg-slate-900 p-6 shadow-xl sm:p-8">
        <div className="flex items-start justify-between gap-4">
          <h2 className="text-xl font-bold tracking-tight text-slate-900 dark:text-slate-100">Valor del inventario</h2>
          <button type="button" onClick={onClose} className="-mr-2 -mt-1 rounded-lg p-2 hover:bg-slate-100 dark:hover:bg-slate-800" aria-label="Cerrar"><X size={20} /></button>
        </div>

        {error && <p className="mt-6 rounded-lg border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/60 px-4 py-3 text-sm text-red-700 dark:text-red-300">{error}</p>}

        {!datos && !error && (
          <div className="flex items-center gap-2 py-16 text-sm text-slate-500 dark:text-slate-400">
            <LoaderCircle size={18} className="animate-spin" />Calculando…
          </div>
        )}

        {datos && !actual && (
          <p className="mt-8 text-sm text-slate-600 dark:text-slate-300">
            Todavía no hay valores cargados. Cargá el valor unitario en la ficha de cada artículo o unidad.
          </p>
        )}

        {actual && (
          <div key={actual.moneda} className="cira-aparecer">
            {datos.monedas.length > 1 && (
              <div className="mt-5 inline-flex rounded-lg border border-slate-200 dark:border-slate-700 p-0.5" role="tablist" aria-label="Moneda">
                {datos.monedas.map((m) => (
                  <button
                    key={m.moneda}
                    type="button"
                    role="tab"
                    aria-selected={m.moneda === actual.moneda}
                    onClick={() => setMonedaElegida(m.moneda)}
                    className={`rounded-md px-3 py-1.5 text-sm font-semibold ${
                      m.moneda === actual.moneda
                        ? 'bg-blue-700 dark:bg-blue-600 text-white'
                        : 'text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
                    }`}
                  >
                    {m.moneda}
                  </button>
                ))}
              </div>
            )}

            {/* Total */}
            <div className="mt-6">
              <p className="text-sm text-slate-500 dark:text-slate-400">En depósito</p>
              <p className="mt-1 flex items-baseline gap-2 tabular-nums">
                <span className="text-4xl font-bold tracking-tight text-slate-900 dark:text-slate-50">{monto(actual.total_value)}</span>
                <span className="text-lg font-semibold text-slate-500 dark:text-slate-400">{actual.moneda}</span>
              </p>
              <dl className="mt-4 grid grid-cols-2 gap-3">
                <div className="rounded-xl bg-slate-50 dark:bg-slate-950 px-4 py-3">
                  <dt className="text-xs text-slate-500 dark:text-slate-400">Artículos por cantidad</dt>
                  <dd className="mt-1 text-sm font-semibold tabular-nums text-slate-800 dark:text-slate-100">{monto(actual.articulos_value)} {actual.moneda}</dd>
                </div>
                <div className="rounded-xl bg-slate-50 dark:bg-slate-950 px-4 py-3">
                  <dt className="text-xs text-slate-500 dark:text-slate-400">Unidades individuales</dt>
                  <dd className="mt-1 text-sm font-semibold tabular-nums text-slate-800 dark:text-slate-100">{monto(actual.unidades_value)} {actual.moneda}</dd>
                </div>
              </dl>
            </div>

            {/* Por categoría */}
            <section className="mt-8">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Por categoría</h3>
              <ul className="mt-3 space-y-3.5">
                {actual.categorias.map((c, i) => (
                  <li key={c.nombre} title={`${c.nombre}: ${monto(c.total_value)} ${actual.moneda} · ${c.elementos} ${c.elementos === 1 ? 'elemento' : 'elementos'}`}>
                    <div className="flex items-baseline justify-between gap-3 text-sm">
                      <span className="truncate text-slate-700 dark:text-slate-200">{c.nombre}</span>
                      <span className="shrink-0 tabular-nums">
                        <span className="font-semibold text-slate-900 dark:text-slate-100">{monto(c.total_value)}</span>
                        <span className="ml-2 inline-block w-12 text-right text-xs text-slate-500 dark:text-slate-400">{porcentaje(c.porcentaje)}</span>
                      </span>
                    </div>
                    <div className="mt-1.5 h-2 rounded-full bg-slate-100 dark:bg-slate-800">
                      <div
                        className="barra-crecer h-2 rounded-full bg-blue-600 dark:bg-blue-500"
                        style={{
                          width: `${mayor ? Math.max((Number(c.total_value) / mayor) * 100, 1.5) : 0}%`,
                          animationDelay: `${i * 60}ms`,
                        }}
                      />
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          </div>
        )}

        {datos && sinValor > 0 && (
          <p className="mt-8 flex gap-2.5 rounded-xl border border-amber-200 dark:border-amber-900 bg-amber-50 dark:bg-amber-950/50 px-4 py-3 text-sm text-amber-900 dark:text-amber-200">
            <Info size={17} className="mt-0.5 shrink-0" />
            <span>
              El total no incluye {[
                datos.sin_valor.articulos ? `${datos.sin_valor.articulos} ${datos.sin_valor.articulos === 1 ? 'artículo' : 'artículos'} con existencias` : '',
                datos.sin_valor.unidades ? `${datos.sin_valor.unidades} ${datos.sin_valor.unidades === 1 ? 'unidad' : 'unidades'}` : '',
              ].filter(Boolean).join(' ni ')} sin valor cargado.
            </span>
          </p>
        )}
      </aside>
    </div>
  );
}
