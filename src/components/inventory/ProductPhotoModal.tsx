import { useCallback, useEffect, useRef, useState, type PointerEvent } from 'react';
import { ImagePlus, LoaderCircle, Trash2, X, ZoomIn, ZoomOut } from 'lucide-react';
import { quitarFotoProducto, subirFotoProducto } from '../../services/inventoryService';
import { cargarImagen } from '../assistant/fotos';
import type { Producto } from '../../types/inventory';

type Props = { producto: Producto; onClose: () => void; onSaved: (producto: Producto) => void };

// La foto final es cuadrada; el servidor la deja en 800 px. Se envía un poco más grande
// para que el achique final sea parejo, y con un mínimo para que no quede borrosa.
const LADO_SALIDA = 1200;
const LADO_MINIMO = 400;
const ZOOM_MAXIMO = 4;
// Recuadro guía: el objeto debe quedar adentro, así todas las fotos tienen el mismo margen.
const MARGEN_GUIA = 0.08;

type Edicion = { imagen: HTMLImageElement; zoom: number; x: number; y: number };

/** Posición y tamaño en unidades del visor (1 = lado del visor). */
function geometria(e: Edicion) {
  const { naturalWidth: w, naturalHeight: h } = e.imagen;
  const escala = e.zoom / Math.min(w, h);
  return { w, h, escala, ancho: w * escala, alto: h * escala };
}

function limitar(e: Edicion): Edicion {
  const { ancho, alto } = geometria(e);
  return { ...e, x: Math.min(0, Math.max(1 - ancho, e.x)), y: Math.min(0, Math.max(1 - alto, e.y)) };
}

function centrada(imagen: HTMLImageElement): Edicion {
  const base = { imagen, zoom: 1, x: 0, y: 0 };
  const { ancho, alto } = geometria(base);
  return { ...base, x: (1 - ancho) / 2, y: (1 - alto) / 2 };
}

/** Lado del recorte en píxeles reales de la foto. */
const ladoRecorte = (e: Edicion) => Math.round(1 / geometria(e).escala);

function recortar(e: Edicion): string {
  const { escala } = geometria(e);
  const lado = 1 / escala;
  const salida = Math.min(LADO_SALIDA, Math.round(lado));
  const canvas = document.createElement('canvas');
  canvas.width = salida;
  canvas.height = salida;
  const contexto = canvas.getContext('2d');
  if (!contexto) throw new Error('El navegador no pudo procesar la foto.');
  contexto.fillStyle = '#ffffff';
  contexto.fillRect(0, 0, salida, salida);
  contexto.imageSmoothingQuality = 'high';
  contexto.drawImage(e.imagen, -e.x / escala, -e.y / escala, lado, lado, 0, 0, salida, salida);
  const url = canvas.toDataURL('image/jpeg', 0.92);
  return url.slice(url.indexOf(',') + 1);
}

/** Carga, recorta o quita la foto del artículo. Todas quedan cuadradas y con el mismo encuadre. */
export default function ProductPhotoModal({ producto, onClose, onSaved }: Props) {
  const [edicion, setEdicion] = useState<Edicion | null>(null);
  const [vista, setVista] = useState<string | null>(null);
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState('');
  const visorRef = useRef<HTMLDivElement>(null);
  const archivoRef = useRef<HTMLInputElement>(null);
  const arrastre = useRef<{ px: number; py: number } | null>(null);

  useEffect(() => {
    const alPresionar = (event: KeyboardEvent) => { if (event.key === 'Escape' && !guardando) onClose(); };
    window.addEventListener('keydown', alPresionar);
    return () => window.removeEventListener('keydown', alPresionar);
  }, [onClose, guardando]);

  useEffect(() => () => { if (vista) URL.revokeObjectURL(vista); }, [vista]);

  const elegir = useCallback(async (archivo: File | undefined) => {
    if (!archivo) return;
    setError('');
    if (!archivo.type.startsWith('image/')) { setError('Elegí un archivo de imagen (JPG, PNG o WebP).'); return; }
    try {
      const imagen = await cargarImagen(archivo);
      if (Math.min(imagen.naturalWidth, imagen.naturalHeight) < LADO_MINIMO) {
        setError(`La foto tiene poca resolución. Usá una de al menos ${LADO_MINIMO} × ${LADO_MINIMO} px.`);
        return;
      }
      setVista(URL.createObjectURL(archivo));
      setEdicion(centrada(imagen));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo leer la foto.');
    }
  }, []);

  useEffect(() => {
    const alPegar = (event: ClipboardEvent) => {
      const archivo = Array.from(event.clipboardData?.files ?? []).find((f) => f.type.startsWith('image/'));
      if (archivo) { event.preventDefault(); void elegir(archivo); }
    };
    window.addEventListener('paste', alPegar);
    return () => window.removeEventListener('paste', alPegar);
  }, [elegir]);

  function cambiarZoom(zoom: number) {
    setEdicion((e) => {
      if (!e) return e;
      // Mantiene en el centro lo que estaba en el centro.
      const { escala } = geometria(e);
      const cx = (0.5 - e.x) / escala;
      const cy = (0.5 - e.y) / escala;
      const nueva = { ...e, zoom };
      const { escala: escalaNueva } = geometria(nueva);
      return limitar({ ...nueva, x: 0.5 - cx * escalaNueva, y: 0.5 - cy * escalaNueva });
    });
  }

  function alApretar(event: PointerEvent<HTMLDivElement>) {
    event.currentTarget.setPointerCapture(event.pointerId);
    arrastre.current = { px: event.clientX, py: event.clientY };
  }

  function alMover(event: PointerEvent<HTMLDivElement>) {
    const visor = visorRef.current;
    if (!arrastre.current || !visor) return;
    const dx = (event.clientX - arrastre.current.px) / visor.clientWidth;
    const dy = (event.clientY - arrastre.current.py) / visor.clientWidth;
    arrastre.current = { px: event.clientX, py: event.clientY };
    setEdicion((e) => (e ? limitar({ ...e, x: e.x + dx, y: e.y + dy }) : e));
  }

  async function guardar() {
    if (!edicion) return;
    setGuardando(true);
    setError('');
    try {
      onSaved(await subirFotoProducto(producto.id, recortar(edicion)));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo guardar la foto.');
      setGuardando(false);
    }
  }

  async function quitar() {
    setGuardando(true);
    setError('');
    try {
      onSaved(await quitarFotoProducto(producto.id));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo quitar la foto.');
      setGuardando(false);
    }
  }

  const poca = edicion ? ladoRecorte(edicion) < LADO_MINIMO : false;
  const geo = edicion ? geometria(edicion) : null;

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-950/50 p-4">
      <button type="button" className="absolute inset-0 cursor-default" aria-label="Cerrar" onClick={() => { if (!guardando) onClose(); }} />
      <div role="dialog" aria-modal="true" aria-label="Foto del artículo" className="relative z-10 w-full max-w-md rounded-2xl bg-white dark:bg-slate-900 p-5 shadow-2xl sm:p-6">
        <div className="flex items-start justify-between gap-4">
          <h2 className="text-lg font-bold text-slate-900 dark:text-slate-100">Foto del artículo</h2>
          <button type="button" onClick={onClose} disabled={guardando} className="-mr-2 -mt-1 rounded-lg p-2 hover:bg-slate-100 dark:hover:bg-slate-800" aria-label="Cerrar"><X size={20} /></button>
        </div>

        <input ref={archivoRef} type="file" accept="image/*" hidden onChange={(e) => { void elegir(e.target.files?.[0]); e.target.value = ''; }} />

        {edicion && geo && vista ? (
          <>
            <div
              ref={visorRef}
              onPointerDown={alApretar}
              onPointerMove={alMover}
              onPointerUp={() => { arrastre.current = null; }}
              onPointerCancel={() => { arrastre.current = null; }}
              className="relative mt-4 aspect-square w-full cursor-grab touch-none select-none overflow-hidden rounded-xl bg-white active:cursor-grabbing"
            >
              <img
                src={vista}
                alt="Foto a recortar"
                draggable={false}
                className="pointer-events-none absolute max-w-none"
                style={{ left: `${edicion.x * 100}%`, top: `${edicion.y * 100}%`, width: `${geo.ancho * 100}%`, height: `${geo.alto * 100}%` }}
              />
              <div
                className="pointer-events-none absolute rounded-lg border-2 border-dashed border-white/90 shadow-[0_0_0_1px_rgba(15,23,42,0.35)]"
                style={{ inset: `${MARGEN_GUIA * 100}%` }}
              />
            </div>
            <p className="mt-2 text-center text-xs text-slate-500 dark:text-slate-400">Arrastrá para encuadrar. Dejá el objeto completo dentro del recuadro.</p>

            <div className="mt-3 flex items-center gap-3">
              <ZoomOut size={17} className="shrink-0 text-slate-400" />
              <input
                type="range"
                min={1}
                max={ZOOM_MAXIMO}
                step={0.01}
                value={edicion.zoom}
                onChange={(e) => cambiarZoom(Number(e.target.value))}
                aria-label="Zoom"
                className="w-full accent-blue-700"
              />
              <ZoomIn size={17} className="shrink-0 text-slate-400" />
            </div>
            {poca && <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">Con este zoom la foto queda con poca resolución. Alejá un poco.</p>}
          </>
        ) : (
          <>
            {producto.image_url ? (
              <img src={producto.image_url} alt={producto.name ?? 'Foto del artículo'} className="mt-4 aspect-square w-full rounded-xl border border-slate-200 dark:border-slate-700 object-cover" />
            ) : (
              <button
                type="button"
                onClick={() => archivoRef.current?.click()}
                className="mt-4 flex aspect-square w-full flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed border-slate-300 dark:border-slate-600 text-slate-500 dark:text-slate-400 hover:border-blue-400 hover:text-blue-700 dark:hover:text-blue-300"
              >
                <ImagePlus size={32} />
                <span className="text-sm font-semibold">Elegir o sacar una foto</span>
                <span className="text-xs">También podés pegarla con Ctrl+V</span>
              </button>
            )}
            <p className="mt-3 text-xs leading-5 text-slate-500 dark:text-slate-400">
              Para que todas se vean iguales: fondo liso y claro, buena luz, el objeto completo y de frente.
            </p>
          </>
        )}

        {error && <p className="mt-3 rounded-lg border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/60 px-3 py-2 text-sm text-red-700 dark:text-red-300">{error}</p>}

        <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
          <div>
            {!edicion && producto.image_url && (
              <button type="button" onClick={() => void quitar()} disabled={guardando} className="inline-flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-red-700 dark:text-red-300 hover:bg-red-50 dark:hover:bg-red-950/60 disabled:opacity-50">
                <Trash2 size={15} />Quitar foto
              </button>
            )}
          </div>
          <div className="flex gap-2">
            {(edicion || producto.image_url) && (
              <button type="button" onClick={() => archivoRef.current?.click()} disabled={guardando} className="rounded-lg border border-slate-300 dark:border-slate-600 px-3 py-2 text-sm font-medium hover:bg-slate-50 dark:hover:bg-slate-800 disabled:opacity-50">
                {edicion ? 'Elegir otra' : 'Cambiar foto'}
              </button>
            )}
            {edicion && (
              <button type="button" onClick={() => void guardar()} disabled={guardando || poca} className="inline-flex items-center gap-2 rounded-lg bg-blue-700 dark:bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50">
                {guardando && <LoaderCircle size={15} className="animate-spin" />}Guardar foto
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
