import { useId, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { ChevronDown } from 'lucide-react';
import type { Ubicacion } from '../types/inventory';

type Props = {
  ubicaciones: Ubicacion[];
  /** '' = sin elegir, 'none' = sin ubicación identificada, o el id como texto. */
  value: string;
  onChange: (value: string) => void;
  /** Texto de la opción "sin ubicación"; si se omite, no se ofrece. */
  noneLabel?: string;
  placeholder?: string;
  disabled?: boolean;
  /** Dato breve a la derecha de cada opción (p. ej. la existencia en esa ubicación). */
  detail?: (value: string) => string | null | undefined;
  'aria-label'?: string;
};

type Opcion = { value: string; label: string; name: string };

const normalizar = (texto: string) =>
  texto.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const palabras = (texto: string) => normalizar(texto).split(/[\s/\-_.]+/).filter(Boolean);

const etiquetaUbicacion = (u: Ubicacion) => (u.parent_name ? `${u.parent_name} / ${u.name}` : u.name);

/**
 * Selector de ubicación con búsqueda: al escribir "d1" o "d" filtra y prioriza
 * las ubicaciones cuyo propio nombre empieza así (Estantería D1, D2...).
 */
export default function LocationPicker({
  ubicaciones, value, onChange, noneLabel, placeholder = 'Escribí para buscar (ej.: D1)', disabled, detail, ...rest
}: Props) {
  const [abierto, setAbierto] = useState(false);
  const [consulta, setConsulta] = useState('');
  const [resaltado, setResaltado] = useState(0);
  const listaRef = useRef<HTMLUListElement>(null);
  const listaId = useId();

  const opciones = useMemo<Opcion[]>(() => [
    ...(noneLabel ? [{ value: 'none', label: noneLabel, name: noneLabel }] : []),
    ...ubicaciones.map((u) => ({ value: String(u.id), label: etiquetaUbicacion(u), name: u.name })),
  ], [ubicaciones, noneLabel]);

  const filtradas = useMemo(() => {
    const terminos = palabras(consulta);
    if (terminos.length === 0) return opciones;
    const puntuadas: { opcion: Opcion; puntaje: number; orden: number }[] = [];
    opciones.forEach((opcion, orden) => {
      const etiqueta = normalizar(opcion.label);
      if (!terminos.every((t) => etiqueta.includes(t))) return;
      const delNombre = palabras(opcion.name);
      const deEtiqueta = palabras(opcion.label);
      const puntaje = terminos.every((t) => delNombre.some((p) => p.startsWith(t))) ? 0
        : terminos.every((t) => deEtiqueta.some((p) => p.startsWith(t))) ? 1 : 2;
      puntuadas.push({ opcion, puntaje, orden });
    });
    return puntuadas.sort((a, b) => a.puntaje - b.puntaje || a.orden - b.orden).map((p) => p.opcion);
  }, [opciones, consulta]);

  const seleccionada = opciones.find((o) => o.value === value);

  function abrir() {
    if (disabled || abierto) return;
    setConsulta('');
    setResaltado(Math.max(0, opciones.findIndex((o) => o.value === value)));
    setAbierto(true);
  }

  function elegir(opcion: Opcion | undefined) {
    if (opcion) onChange(opcion.value);
    setAbierto(false);
    setConsulta('');
  }

  function mover(indice: number) {
    const limite = Math.max(0, Math.min(indice, filtradas.length - 1));
    setResaltado(limite);
    listaRef.current?.children[limite]?.scrollIntoView({ block: 'nearest' });
  }

  function teclado(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (!abierto) { abrir(); return; }
      mover(resaltado + (event.key === 'ArrowDown' ? 1 : -1));
    } else if (event.key === 'Enter') {
      if (!abierto) return;
      event.preventDefault(); // que Enter elija la opción y no envíe el formulario
      elegir(filtradas[resaltado]);
    } else if (event.key === 'Escape' && abierto) {
      event.preventDefault();
      event.stopPropagation();
      setAbierto(false);
      setConsulta('');
    }
  }

  return (
    <div className="relative">
      <input
        type="text"
        role="combobox"
        aria-expanded={abierto}
        aria-controls={listaId}
        aria-autocomplete="list"
        aria-activedescendant={abierto && filtradas[resaltado] ? `${listaId}-${filtradas[resaltado].value}` : undefined}
        aria-label={rest['aria-label']}
        autoComplete="off"
        disabled={disabled}
        value={abierto ? consulta : seleccionada?.label ?? ''}
        placeholder={abierto && seleccionada ? seleccionada.label : placeholder}
        onFocus={abrir}
        onClick={abrir}
        onBlur={() => { setAbierto(false); setConsulta(''); }}
        onChange={(event) => { setConsulta(event.target.value); setResaltado(0); setAbierto(true); }}
        onKeyDown={teclado}
        className="w-full rounded-lg border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-900 py-2.5 pl-3 pr-9 text-sm outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-100 dark:focus:ring-blue-950 disabled:bg-slate-100 dark:disabled:bg-slate-800"
      />
      <ChevronDown size={16} className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-slate-400" />
      {abierto && (
        <ul
          ref={listaRef}
          id={listaId}
          role="listbox"
          className="absolute z-20 mt-1 max-h-60 w-full overflow-y-auto rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 py-1 text-sm shadow-lg"
        >
          {filtradas.length === 0 ? (
            <li className="px-3 py-2 text-slate-500 dark:text-slate-400">Ninguna ubicación coincide con «{consulta}».</li>
          ) : filtradas.map((opcion, indice) => {
            const dato = detail?.(opcion.value);
            return (
              <li
                key={opcion.value}
                id={`${listaId}-${opcion.value}`}
                role="option"
                aria-selected={opcion.value === value}
                onMouseDown={(event) => { event.preventDefault(); elegir(opcion); }}
                onMouseEnter={() => setResaltado(indice)}
                className={`flex cursor-pointer items-center justify-between gap-3 px-3 py-2 ${indice === resaltado ? 'bg-blue-50 dark:bg-blue-950/60' : ''} ${opcion.value === value ? 'font-semibold' : ''}`}
              >
                <span className="truncate">{opcion.label}</span>
                {dato && <span className="shrink-0 text-xs tabular-nums text-slate-500 dark:text-slate-400">{dato}</span>}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
