import { useCallback, useState, type ReactNode } from 'react';
import { LoaderCircle, Save } from 'lucide-react';
import LocationPicker from '../LocationPicker';
import { useLoadEffect } from '../../hooks/useLoadEffect';
import { useAuth } from '../../auth/useAuth';
import {
  editarPropuestaAsistente,
  obtenerCategorias,
  obtenerTipos,
  obtenerUbicaciones,
} from '../../services/inventoryService';
import type {
  CambioPropuesta,
  Categoria,
  EntradaCambio,
  PropuestaAsistente,
  TipoComponente,
  Ubicacion,
  UbicacionCambio,
} from '../../types/inventory';

type Props = {
  propuesta: PropuestaAsistente;
  onGuardada: (propuesta: PropuestaAsistente) => void;
  onDescartar: () => void;
};

type Catalogos = { ubicaciones: Ubicacion[]; categorias: Categoria[]; tipos: TipoComponente[] };

const campo = 'w-full rounded-lg border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-sm outline-none focus:border-blue-500';
const resaltado = 'border-amber-400! ring-2 ring-amber-100 dark:ring-amber-950';

// La tarjeta usa id / 'sin' / null; el selector de ubicación usa texto: id, 'none' o ''.
const aSelector = (valor: UbicacionCambio | undefined) => (valor === 'sin' ? 'none' : valor == null ? '' : String(valor));
const deSelector = (valor: string): UbicacionCambio => (valor === 'none' ? 'sin' : valor === '' ? null : Number(valor));

function Campo({ etiqueta, falta, ancho, children }: { etiqueta: string; falta?: boolean; ancho?: boolean; children: ReactNode }) {
  return (
    <label className={`block ${ancho ? 'sm:col-span-2' : ''}`}>
      <span className={`mb-1 block text-xs font-medium ${falta ? 'text-amber-700 dark:text-amber-300' : 'text-slate-500 dark:text-slate-400'}`}>
        {etiqueta}{falta && ' · falta completar'}
      </span>
      {children}
    </label>
  );
}

/** Formulario para completar o corregir los cambios que preparó CIRA antes de confirmarlos. */
export default function ProposalEditor({ propuesta, onGuardada, onDescartar }: Props) {
  const { canEditPrices } = useAuth();
  const [borrador, setBorrador] = useState<EntradaCambio[]>(() => propuesta.cambios.map((c) => structuredClone(c.entrada)));
  const [nota, setNota] = useState(propuesta.nota ?? '');
  const [catalogos, setCatalogos] = useState<Catalogos | null>(null);
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState('');

  const cargar = useCallback(async () => {
    try {
      const [ubicaciones, categorias, tipos] = await Promise.all([obtenerUbicaciones(), obtenerCategorias(), obtenerTipos()]);
      setCatalogos({
        ubicaciones: ubicaciones.filter((u) => u.active),
        categorias: categorias.filter((c) => c.active),
        tipos: tipos.filter((t) => t.active),
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudieron cargar las ubicaciones.');
    }
  }, []);
  useLoadEffect(cargar);

  function cambiar(indice: number, cambios: Partial<EntradaCambio>) {
    setBorrador((actual) => actual.map((e, i) => (i === indice ? { ...e, ...cambios } : e)));
  }

  async function guardar() {
    setGuardando(true);
    setError('');
    try {
      onGuardada(await editarPropuestaAsistente(propuesta.id, borrador, nota.trim() || null));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudieron guardar los cambios.');
    } finally {
      setGuardando(false);
    }
  }

  if (!catalogos) {
    return (
      <div className="flex items-center gap-2 px-4 py-6 text-sm text-slate-500 dark:text-slate-400">
        {error || <><LoaderCircle size={16} className="animate-spin" />Cargando…</>}
      </div>
    );
  }

  const texto = (indice: number, clave: keyof EntradaCambio, etiqueta: string, falta = false, ancho = false) => (
    <Campo etiqueta={etiqueta} falta={falta} ancho={ancho}>
      <input
        value={(borrador[indice][clave] as string | null | undefined) ?? ''}
        onChange={(e) => cambiar(indice, { [clave]: e.target.value || null })}
        className={`${campo} ${falta ? resaltado : ''}`}
      />
    </Campo>
  );

  const ubicacion = (indice: number, clave: 'ubicacion' | 'origen' | 'destino', etiqueta: string, falta: boolean, conSin = false) => (
    <Campo etiqueta={etiqueta} falta={falta}>
      <div className={falta ? `rounded-lg ${resaltado}` : ''}>
        <LocationPicker
          aria-label={etiqueta}
          ubicaciones={catalogos.ubicaciones}
          noneLabel={conSin ? 'Sin ubicación identificada' : undefined}
          value={aSelector(borrador[indice][clave])}
          onChange={(valor) => cambiar(indice, { [clave]: deSelector(valor) })}
        />
      </div>
    </Campo>
  );

  function editor(cambio: CambioPropuesta, indice: number) {
    const e = borrador[indice];
    const falta = (nombre: string) => cambio.faltan.includes(nombre);
    const cantidad = (
      <Campo etiqueta={e.tipo === 'ajuste' ? 'Cantidad contada' : 'Cantidad'} falta={falta('cantidad')}>
        <input
          type="number" min={0} step="any" inputMode="decimal"
          value={e.cantidad ?? ''}
          onChange={(ev) => cambiar(indice, { cantidad: ev.target.value || null })}
          className={`${campo} tabular-nums ${falta('cantidad') ? resaltado : ''}`}
        />
      </Campo>
    );

    switch (e.tipo) {
      case 'ingreso':
      case 'retiro':
      case 'ajuste':
        return <>{cantidad}{ubicacion(indice, 'ubicacion', 'Ubicación', falta('ubicación'), e.tipo !== 'ingreso')}</>;
      case 'traslado':
        return (
          <>
            {cantidad}
            <span className="hidden sm:block" />
            {ubicacion(indice, 'origen', 'Origen', falta('origen'), true)}
            {ubicacion(indice, 'destino', 'Destino', falta('destino'))}
          </>
        );
      case 'mover_unidad':
        return ubicacion(indice, 'destino', 'Destino', falta('destino'));
      case 'crear_unidad':
        return (
          <>
            {texto(indice, 'serie', 'Número de serie')}
            {texto(indice, 'fabricante', 'Fabricante', falta('fabricante'))}
            {ubicacion(indice, 'ubicacion', 'Ubicación', falta('ubicación'))}
            <Campo etiqueta="Estado">
              <select value={e.estado ?? 'unverified'} onChange={(ev) => cambiar(indice, { estado: ev.target.value as EntradaCambio['estado'] })} className={campo}>
                <option value="unverified">Sin verificar</option>
                <option value="functional">Operativo</option>
                <option value="damaged">Averiado</option>
              </select>
            </Campo>
            {texto(indice, 'observaciones', 'Observaciones', false, true)}
          </>
        );
      case 'crear_articulo': {
        const tipoCambiado = e.tipo_componente !== cambio.entrada.tipo_componente;
        return (
          <>
            {texto(indice, 'nombre', 'Nombre', falta('nombre'), true)}
            <Campo etiqueta="Seguimiento">
              <select
                value={e.seguimiento ?? 'cantidad'}
                onChange={(ev) => cambiar(indice, { seguimiento: ev.target.value as 'cantidad' | 'unidad' })}
                className={campo}
              >
                <option value="cantidad">Por cantidad</option>
                <option value="unidad">Por unidad</option>
              </select>
            </Campo>
            {e.seguimiento === 'unidad' ? (
              <Campo etiqueta="Prefijo de código" falta={falta('prefijo')}>
                <input
                  value={e.prefijo ?? ''}
                  onChange={(ev) => cambiar(indice, { prefijo: ev.target.value.toUpperCase().replace(/[^A-Z0-9]/g, '') || null })}
                  maxLength={10}
                  className={`${campo} font-mono ${falta('prefijo') ? resaltado : ''}`}
                />
              </Campo>
            ) : <span className="hidden sm:block" />}
            <Campo etiqueta="Categoría">
              <select value={e.categoria ?? ''} onChange={(ev) => cambiar(indice, { categoria: ev.target.value ? Number(ev.target.value) : null })} className={campo}>
                <option value="">Sin categoría</option>
                {catalogos.categorias.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </Campo>
            <Campo etiqueta="Tipo de componente">
              <select
                value={e.tipo_componente ?? ''}
                onChange={(ev) => cambiar(indice, { tipo_componente: ev.target.value ? Number(ev.target.value) : null, caracteristicas: {} })}
                className={campo}
              >
                <option value="">Sin tipo</option>
                {catalogos.tipos.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select>
            </Campo>
            {texto(indice, 'marca', 'Marca')}
            {texto(indice, 'modelo', 'Modelo')}
            {texto(indice, 'descripcion', 'Descripción', false, true)}
            {!tipoCambiado && cambio.caracteristicas.map((c) => {
              const faltaEsta = falta(`característica ${c.nombre}`);
              return (
                <Campo key={c.id} etiqueta={`${c.nombre}${c.unidad ? ` (${c.unidad})` : ''}`} falta={faltaEsta}>
                  <input
                    value={e.caracteristicas?.[String(c.id)] ?? ''}
                    onChange={(ev) => cambiar(indice, { caracteristicas: { ...e.caracteristicas, [String(c.id)]: ev.target.value } })}
                    className={`${campo} ${faltaEsta ? resaltado : ''}`}
                  />
                </Campo>
              );
            })}
            {tipoCambiado && (
              <p className="text-xs text-slate-500 dark:text-slate-400 sm:col-span-2">Guardá para ver las características del tipo elegido.</p>
            )}
            {canEditPrices && (
              <>
                <Campo etiqueta="Valor unitario">
                  <input
                    type="number" min={0} step="any" inputMode="decimal"
                    value={e.valor ?? ''}
                    onChange={(ev) => cambiar(indice, { valor: ev.target.value || null })}
                    className={`${campo} tabular-nums`}
                  />
                </Campo>
                <Campo etiqueta="Moneda">
                  <select value={e.moneda ?? 'PYG'} onChange={(ev) => cambiar(indice, { moneda: ev.target.value })} className={campo}>
                    <option value="PYG">PYG</option>
                    <option value="USD">USD</option>
                  </select>
                </Campo>
              </>
            )}
          </>
        );
      }
    }
  }

  return (
    <div>
      <ul className="divide-y divide-slate-100 dark:divide-slate-800 px-4">
        {propuesta.cambios.map((cambio, indice) => (
          <li key={indice} className="py-3">
            <p className="mb-2 text-sm font-medium text-slate-800 dark:text-slate-100">{cambio.titulo}</p>
            <div className="grid gap-2.5 sm:grid-cols-2">{editor(cambio, indice)}</div>
          </li>
        ))}
      </ul>
      <div className="px-4 pb-3">
        <Campo etiqueta="Nota">
          <input value={nota} onChange={(e) => setNota(e.target.value)} maxLength={500} placeholder="Motivo u observación (opcional)" className={campo} />
        </Campo>
      </div>
      <div className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-100 dark:border-slate-800 px-4 py-3">
        {error && <p className="mr-auto text-xs text-red-600 dark:text-red-400">{error}</p>}
        <button
          type="button"
          onClick={onDescartar}
          disabled={guardando}
          className="rounded-lg border border-slate-300 dark:border-slate-600 px-3 py-1.5 text-sm font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 disabled:opacity-50"
        >
          Descartar
        </button>
        <button
          type="button"
          onClick={() => void guardar()}
          disabled={guardando}
          className="inline-flex items-center gap-1.5 rounded-lg bg-blue-700 dark:bg-blue-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
        >
          {guardando ? <LoaderCircle size={15} className="animate-spin" /> : <Save size={15} />}
          Guardar cambios
        </button>
      </div>
    </div>
  );
}
