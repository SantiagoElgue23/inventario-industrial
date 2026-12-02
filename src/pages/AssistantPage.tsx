import { useCallback, useEffect, useRef, useState, type ClipboardEvent, type FormEvent, type KeyboardEvent } from 'react';
import { useSearchParams } from 'react-router';
import { ImagePlus, SendHorizontal, SquarePen, Trash2, X } from 'lucide-react';
import {
  eliminarConversacionAsistente,
  enviarMensajeAsistente,
  listarConversacionesAsistente,
  obtenerConversacionAsistente,
  obtenerEstadoAsistente,
} from '../services/inventoryService';
import type { ConversacionAsistenteResumen, MensajeAsistente, PropuestaAsistente } from '../types/inventory';
import { useLoadEffect } from '../hooks/useLoadEffect';
import { useAuth } from '../auth/useAuth';
import CiraLogo, { type Destello } from '../components/assistant/CiraLogo';
import ProposalCard from '../components/assistant/ProposalCard';
import { MAX_FOTOS, prepararFoto, type FotoAdjunta } from '../components/assistant/fotos';

function saludo(nombre: string | undefined): string {
  const hora = new Date().getHours();
  const momento = hora < 12 ? 'Buen día' : hora < 20 ? 'Buenas tardes' : 'Buenas noches';
  if (!nombre) return momento;
  return `${momento}, ${nombre.charAt(0).toUpperCase()}${nombre.slice(1)}`;
}

export default function AssistantPage() {
  const { account } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const conversationId = Number(searchParams.get('c')) || null;

  const [disponible, setDisponible] = useState<boolean | null>(null);
  const [recientes, setRecientes] = useState<ConversacionAsistenteResumen[]>([]);
  const [mensajes, setMensajes] = useState<MensajeAsistente[]>([]);
  const [texto, setTexto] = useState('');
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState('');
  const [vigente, setVigente] = useState(true);
  const [destello, setDestello] = useState<Destello | null>(null);
  const [fotos, setFotos] = useState<FotoAdjunta[]>([]);
  const [ampliada, setAmpliada] = useState<string | null>(null);
  // Conversación que se está por eliminar (se pide confirmación en la misma fila).
  const [porEliminar, setPorEliminar] = useState<number | null>(null);
  const [eliminando, setEliminando] = useState(false);
  const [verTodas, setVerTodas] = useState(false);
  const archivoRef = useRef<HTMLInputElement>(null);
  // Conversación cuyos mensajes ya están en pantalla (evita recargar la que se acaba de crear).
  const cargada = useRef<number | null>(null);
  const finRef = useRef<HTMLDivElement>(null);

  const cargarInicio = useCallback(async () => {
    try {
      const [estado, lista] = await Promise.all([obtenerEstadoAsistente(), listarConversacionesAsistente()]);
      setDisponible(estado.disponible);
      setRecientes(lista);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo consultar a CIRA.');
    }
  }, []);
  useLoadEffect(cargarInicio);

  const cargarConversacion = useCallback(async () => {
    if (conversationId === null || cargada.current === conversationId) return;
    try {
      const conversacion = await obtenerConversacionAsistente(conversationId);
      cargada.current = conversationId;
      setMensajes(conversacion.messages);
      setVigente(conversacion.vigente);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo abrir la conversación.');
    }
  }, [conversationId]);
  useLoadEffect(cargarConversacion);

  useEffect(() => {
    finRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [mensajes, enviando]);

  useEffect(() => {
    if (!ampliada) return;
    const alPresionarTecla = (event: globalThis.KeyboardEvent) => { if (event.key === 'Escape') setAmpliada(null); };
    window.addEventListener('keydown', alPresionarTecla);
    return () => window.removeEventListener('keydown', alPresionarTecla);
  }, [ampliada]);

  function nuevaConversacion() {
    cargada.current = null;
    setMensajes([]);
    setVigente(true);
    setError('');
    setTexto('');
    setFotos([]);
    setPorEliminar(null);
    setSearchParams({});
    void cargarInicio();
  }

  function abrirConversacion(id: number) {
    cargada.current = null;
    setMensajes([]);
    setVigente(true);
    setError('');
    setFotos([]);
    setPorEliminar(null);
    setSearchParams({ c: String(id) });
  }

  async function eliminarConversacion(id: number) {
    setEliminando(true);
    setError('');
    try {
      await eliminarConversacionAsistente(id);
      setRecientes((actuales) => actuales.filter((c) => c.id !== id));
      setPorEliminar(null);
      if (id === conversationId) nuevaConversacion();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo eliminar la conversación.');
    } finally {
      setEliminando(false);
    }
  }

  async function adjuntar(archivos: File[]) {
    const lugar = MAX_FOTOS - fotos.length;
    if (archivos.length === 0) return;
    setError(archivos.length > lugar ? `Podés adjuntar hasta ${MAX_FOTOS} fotos por mensaje.` : '');
    try {
      const nuevas = await Promise.all(archivos.slice(0, Math.max(lugar, 0)).map(prepararFoto));
      setFotos((actuales) => [...actuales, ...nuevas].slice(0, MAX_FOTOS));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo leer la foto.');
    }
  }

  function alPegar(event: ClipboardEvent<HTMLTextAreaElement>) {
    const archivos = Array.from(event.clipboardData.files).filter((f) => f.type.startsWith('image/'));
    if (archivos.length > 0) {
      event.preventDefault();
      void adjuntar(archivos);
    }
  }

  function destellar(tipo: Destello['tipo']) {
    setDestello({ tipo, id: Date.now() });
  }

  function actualizarPropuesta(propuesta: PropuestaAsistente) {
    if (propuesta.estado === 'applied') destellar('exito');
    setMensajes((actuales) =>
      actuales.map((m) => (m.propuesta?.id === propuesta.id ? { ...m, propuesta } : m)),
    );
  }

  async function enviar(consulta: string) {
    const limpio = consulta.trim();
    const adjuntas = fotos;
    if ((!limpio && adjuntas.length === 0) || enviando) return;
    setError('');
    setTexto('');
    setFotos([]);
    setPorEliminar(null);
    setEnviando(true);
    setMensajes((actuales) => [...actuales, { role: 'user', text: limpio, imagenes: adjuntas.map((f) => f.vista) }]);
    try {
      const respuesta = await enviarMensajeAsistente(
        conversationId, limpio, adjuntas.map(({ media_type, data }) => ({ media_type, data })),
      );
      setMensajes((actuales) => [
        // Una propuesta nueva reemplaza a la que seguía pendiente.
        ...actuales.map((m) =>
          respuesta.propuesta && m.propuesta?.estado === 'pending'
            ? { ...m, propuesta: { ...m.propuesta, estado: 'replaced' as const } }
            : m,
        ),
        { role: 'assistant', text: respuesta.reply, propuesta: respuesta.propuesta },
      ]);
      if (respuesta.conversation_id !== null && respuesta.conversation_id !== conversationId) {
        cargada.current = respuesta.conversation_id;
        setSearchParams({ c: String(respuesta.conversation_id) });
      }
    } catch (e) {
      // La consulta no se procesó: se quita de la pantalla y vuelve al cuadro de texto.
      setMensajes((actuales) => actuales.slice(0, -1));
      setTexto(limpio);
      setFotos(adjuntas);
      setError(e instanceof Error ? e.message : 'CIRA no pudo responder.');
      destellar('error');
    } finally {
      setEnviando(false);
    }
  }

  function alEnviar(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void enviar(texto);
  }

  function alPresionar(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      void enviar(texto);
    }
  }

  const vacia = mensajes.length === 0 && !enviando;
  const bloqueado = disponible === false;

  const avisos = (
    <>
      {error && (
        <p className="mb-2 rounded-lg border border-red-200 dark:border-red-900 bg-red-50 dark:bg-red-950/60 px-3 py-2 text-left text-sm text-red-700 dark:text-red-300">
          {error}
        </p>
      )}
      {bloqueado && (
        <p className="mb-2 rounded-lg border border-amber-200 dark:border-amber-900 bg-amber-50 dark:bg-amber-950/60 px-3 py-2 text-left text-sm text-amber-800 dark:text-amber-200">
          CIRA todavía no está configurada en el servidor. Pedile al administrador que cargue la clave de la API.
        </p>
      )}
    </>
  );

  const formulario = !vigente ? (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-4 py-3 text-sm text-slate-600 dark:text-slate-300">
      <span>CIRA se actualizó después de esta conversación. Para seguir, empezá una nueva.</span>
      <button type="button" onClick={nuevaConversacion} className="inline-flex items-center gap-2 rounded-lg bg-blue-700 dark:bg-blue-600 px-3.5 py-2 text-sm font-semibold text-white hover:bg-blue-800">
        <SquarePen size={16} />Nueva conversación
      </button>
    </div>
  ) : (
    <form
      onSubmit={alEnviar}
      className="w-full rounded-2xl border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-900 p-2 shadow-sm focus-within:border-[#FF8000] focus-within:ring-4 focus-within:ring-[#FF8000]/15 dark:focus-within:ring-[#FF8000]/20"
    >
      {fotos.length > 0 && (
        <ul className="flex flex-wrap gap-2 px-1 pb-2 pt-1">
          {fotos.map((foto) => (
            <li key={foto.id} className="cira-aparecer relative">
              <img src={foto.vista} alt="Foto adjunta" className="h-16 w-16 rounded-lg border border-slate-200 dark:border-slate-700 object-cover" />
              <button
                type="button"
                onClick={() => setFotos((actuales) => actuales.filter((f) => f.id !== foto.id))}
                aria-label="Quitar foto"
                className="absolute -right-1.5 -top-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-slate-800 dark:bg-slate-200 text-white dark:text-slate-900 shadow hover:bg-slate-900"
              >
                <X size={12} strokeWidth={3} />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex items-end gap-1.5">
        <input
          ref={archivoRef}
          type="file"
          accept="image/*"
          multiple
          hidden
          onChange={(e) => {
            void adjuntar(Array.from(e.target.files ?? []));
            e.target.value = '';
          }}
        />
        <button
          type="button"
          onClick={() => archivoRef.current?.click()}
          disabled={bloqueado || fotos.length >= MAX_FOTOS}
          aria-label="Adjuntar foto"
          title="Adjuntar o sacar una foto"
          className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl text-slate-500 dark:text-slate-400 transition hover:bg-slate-100 hover:text-[#FF8000] dark:hover:bg-slate-800 disabled:opacity-40"
        >
          <ImagePlus size={19} />
        </button>
        <textarea
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
          onKeyDown={alPresionar}
          onPaste={alPegar}
          rows={1}
          maxLength={2000}
          disabled={bloqueado}
          autoFocus
          placeholder={fotos.length > 0 ? 'Contale qué necesitás (opcional)…' : 'Escribí tu mensaje…'}
          aria-label="Mensaje para CIRA"
          className="max-h-40 min-h-10 flex-1 resize-none border-0! bg-transparent! px-1 py-2 text-sm outline-none disabled:opacity-50 [field-sizing:content]"
        />
        <button
          type="submit"
          disabled={enviando || bloqueado || (!texto.trim() && fotos.length === 0)}
          aria-label="Enviar"
          className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#FF8000] text-white transition hover:bg-[#E67300] disabled:opacity-40"
        >
          <SendHorizontal size={18} />
        </button>
      </div>
    </form>
  );

  const fotoAmpliada = ampliada && (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4" onClick={() => setAmpliada(null)}>
      <button type="button" onClick={() => setAmpliada(null)} aria-label="Cerrar" className="absolute right-4 top-4 rounded-lg p-2 text-white hover:bg-white/10">
        <X size={22} />
      </button>
      <img src={ampliada} alt="Foto enviada" className="max-h-full max-w-full rounded-xl object-contain shadow-2xl" />
    </div>
  );

  if (vacia) {
    return (
      <div className="mx-auto flex h-[calc(100dvh-9rem)] max-w-2xl flex-col p-4 sm:p-6 lg:h-screen">
        <div className="flex flex-1 flex-col items-center justify-center text-center">
          <span className="cira-rebote inline-flex">
            <CiraLogo size={76} respira destello={destello} />
          </span>
          <h1
            className="cira-aparecer mt-6 text-2xl font-bold tracking-tight text-slate-900 dark:text-slate-100 sm:text-3xl"
            style={{ animationDelay: '150ms' }}
          >
            {saludo(account?.username)}
          </h1>
          <p
            className="cira-aparecer mt-3 max-w-md text-[15px] leading-7 text-slate-600 dark:text-slate-300"
            style={{ animationDelay: '250ms' }}
          >
            Soy <span className="font-semibold text-[#FF8000]">CIRA</span>, tu asistente del inventario.
            ¿En qué te ayudo hoy?
          </p>
          <div className="cira-aparecer mt-8 w-full" style={{ animationDelay: '350ms' }}>
            {avisos}
            {formulario}
          </div>
          {recientes.length > 0 && (
            <div className="cira-aparecer mt-8 w-full text-left" style={{ animationDelay: '450ms' }}>
              <div className="mb-1.5 flex items-center justify-between px-1">
                <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-400">Retomar</h2>
                {recientes.length > 4 && (
                  <button type="button" onClick={() => setVerTodas((v) => !v)} className="text-xs font-medium text-slate-500 dark:text-slate-400 hover:text-[#FF8000]">
                    {verTodas ? 'Ver menos' : `Ver todas (${recientes.length})`}
                  </button>
                )}
              </div>
              <ul className="max-h-72 overflow-y-auto">
                {(verTodas ? recientes : recientes.slice(0, 4)).map((conversacion) => (
                  <li key={conversacion.id}>
                    {porEliminar === conversacion.id ? (
                      <div className="flex items-center justify-between gap-3 rounded-lg bg-red-50 dark:bg-red-950/50 px-2 py-1.5 text-sm">
                        <span className="truncate text-red-800 dark:text-red-200">¿Eliminar "{conversacion.title}"?</span>
                        <span className="flex shrink-0 gap-1">
                          <button type="button" onClick={() => void eliminarConversacion(conversacion.id)} disabled={eliminando} className="rounded-md bg-red-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-red-700 disabled:opacity-50">Eliminar</button>
                          <button type="button" onClick={() => setPorEliminar(null)} disabled={eliminando} className="rounded-md px-2.5 py-1 text-xs font-medium text-slate-600 dark:text-slate-300 hover:bg-white dark:hover:bg-slate-800">Cancelar</button>
                        </span>
                      </div>
                    ) : (
                      <div className="group flex items-center rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800">
                        <button
                          type="button"
                          onClick={() => abrirConversacion(conversacion.id)}
                          className="flex min-w-0 flex-1 items-center justify-between gap-3 px-2 py-1.5 text-left text-sm text-slate-600 dark:text-slate-300"
                        >
                          <span className="truncate">{conversacion.title}</span>
                          <span className="shrink-0 text-xs text-slate-400">{conversacion.updated_at?.slice(0, 10)}</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => setPorEliminar(conversacion.id)}
                          aria-label={`Eliminar la conversación "${conversacion.title}"`}
                          title="Eliminar conversación"
                          className="mr-1 rounded-md p-1.5 text-slate-400 opacity-0 transition hover:bg-red-50 hover:text-red-600 focus:opacity-100 group-hover:opacity-100 dark:hover:bg-red-950/60 [@media(hover:none)]:opacity-100"
                        >
                          <Trash2 size={14} />
                        </button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
              {porEliminar !== null && (
                <p className="mt-2 px-1 text-xs text-slate-500 dark:text-slate-400">Se borran el chat y sus fotos. Los cambios que ya confirmaste en el inventario se mantienen.</p>
              )}
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto flex h-[calc(100dvh-9rem)] max-w-3xl flex-col p-4 sm:p-6 lg:h-screen">
      <header className="flex items-center justify-between gap-3 border-b border-slate-200 dark:border-slate-800 pb-3">
        <div className="flex items-center gap-3">
          <CiraLogo size={34} activa={enviando} respira destello={destello} />
          <div className="leading-tight">
            <h1 className="text-base font-bold text-[#FF8000]">CIRA</h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">Control Inteligente de Recursos y Activos</p>
          </div>
        </div>
        {conversationId !== null && porEliminar === conversationId ? (
          <div className="flex items-center gap-2 text-sm">
            <span className="hidden text-slate-600 dark:text-slate-300 sm:inline">¿Eliminar esta conversación?</span>
            <button type="button" onClick={() => void eliminarConversacion(conversationId)} disabled={eliminando} className="rounded-lg bg-red-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-red-700 disabled:opacity-50">Eliminar</button>
            <button type="button" onClick={() => setPorEliminar(null)} disabled={eliminando} className="rounded-lg px-3 py-1.5 text-sm font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800">Cancelar</button>
          </div>
        ) : (
          <div className="flex items-center gap-1.5">
            {conversationId !== null && (
              <button
                type="button"
                onClick={() => setPorEliminar(conversationId)}
                disabled={enviando}
                aria-label="Eliminar conversación"
                title="Eliminar conversación"
                className="rounded-lg p-2 text-slate-400 hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-950/60 disabled:opacity-50"
              >
                <Trash2 size={16} />
              </button>
            )}
            <button
              type="button"
              onClick={nuevaConversacion}
              disabled={enviando}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-900 px-3 py-1.5 text-sm font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 disabled:opacity-50"
            >
              <SquarePen size={15} />Nueva
            </button>
          </div>
        )}
      </header>

      <section aria-live="polite" className="min-h-0 flex-1 space-y-5 overflow-y-auto py-5">
        {mensajes.map((mensaje, indice) =>
          mensaje.role === 'user' ? (
            <div key={indice} className="cira-aparecer flex flex-col items-end gap-1.5">
              {mensaje.imagenes && mensaje.imagenes.length > 0 && (
                <div className="flex max-w-[85%] flex-wrap justify-end gap-1.5">
                  {mensaje.imagenes.map((src) => (
                    <button key={src} type="button" onClick={() => setAmpliada(src)} aria-label="Ver foto" className="overflow-hidden rounded-2xl">
                      <img src={src} alt="Foto enviada" loading="lazy" className="h-36 max-w-56 bg-slate-100 dark:bg-slate-800 object-cover transition hover:opacity-90" />
                    </button>
                  ))}
                </div>
              )}
              {mensaje.text && (
                <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-blue-700 dark:bg-blue-600 px-4 py-2.5 text-sm leading-6 text-white">
                  {mensaje.text}
                </p>
              )}
            </div>
          ) : (
            <div key={indice} className="cira-aparecer flex items-start gap-3">
              <span className="mt-0.5"><CiraLogo size={26} /></span>
              <div className="min-w-0 flex-1 space-y-3">
                {mensaje.text && (
                  <p className="whitespace-pre-wrap text-sm leading-6 text-slate-800 dark:text-slate-100">{mensaje.text}</p>
                )}
                {mensaje.propuesta && (
                  <ProposalCard propuesta={mensaje.propuesta} onCambio={actualizarPropuesta} onError={() => destellar('error')} />
                )}
              </div>
            </div>
          ),
        )}
        {enviando && (
          <div className="cira-aparecer flex items-center gap-3">
            <CiraLogo size={26} activa />
            <span className="flex items-center gap-1" aria-label="CIRA está pensando">
              {[0, 150, 300].map((demora) => (
                <span
                  key={demora}
                  className="h-1.5 w-1.5 animate-bounce rounded-full bg-[#FF8000] motion-reduce:animate-none"
                  style={{ animationDelay: `${demora}ms` }}
                />
              ))}
            </span>
          </div>
        )}
        <div ref={finRef} />
      </section>

      {avisos}
      {formulario}
      {fotoAmpliada}
    </div>
  );
}
