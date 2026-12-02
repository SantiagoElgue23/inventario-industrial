import type { FotoAsistente } from '../../types/inventory';

/** Foto lista para enviar a CIRA, con su vista previa local. */
export type FotoAdjunta = FotoAsistente & { id: string; vista: string };

export const MAX_FOTOS = 3;
// Lado mayor con el que el modelo ya lee bien placas y etiquetas; más grande solo encarece.
const LADO_MAXIMO = 1568;
// Identificador local de cada foto adjunta. No usar crypto.randomUUID: el navegador solo lo
// habilita con HTTPS o localhost, y el servidor de la empresa puede usarse por http:// dentro de la red local.
let contador = 0;

export function cargarImagen(archivo: File): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(archivo);
    const imagen = new Image();
    imagen.onload = () => { URL.revokeObjectURL(url); resolve(imagen); };
    imagen.onerror = () => { URL.revokeObjectURL(url); reject(new Error('No se pudo leer la foto. Probá con otra en formato JPG o PNG.')); };
    imagen.src = url;
  });
}

/** Achica la foto en el navegador y la pasa a JPEG: viaja liviana y cuesta menos consultar. */
export async function prepararFoto(archivo: File): Promise<FotoAdjunta> {
  if (!archivo.type.startsWith('image/')) throw new Error('Solo se pueden adjuntar fotos.');
  const imagen = await cargarImagen(archivo);
  const escala = Math.min(1, LADO_MAXIMO / Math.max(imagen.naturalWidth, imagen.naturalHeight));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(imagen.naturalWidth * escala));
  canvas.height = Math.max(1, Math.round(imagen.naturalHeight * escala));
  const contexto = canvas.getContext('2d');
  if (!contexto) throw new Error('El navegador no pudo procesar la foto.');
  contexto.fillStyle = '#ffffff'; // fondo para las imágenes con transparencia
  contexto.fillRect(0, 0, canvas.width, canvas.height);
  contexto.drawImage(imagen, 0, 0, canvas.width, canvas.height);
  const vista = canvas.toDataURL('image/jpeg', 0.85);
  return {
    id: `foto-${++contador}`,
    media_type: 'image/jpeg',
    data: vista.slice(vista.indexOf(',') + 1),
    vista,
  };
}
