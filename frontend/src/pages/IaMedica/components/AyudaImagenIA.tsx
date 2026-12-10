import React from 'react';
import { Alert, Collapse, InputNumber, Typography } from 'antd';
import type { RechazoImagen } from '../../../services/iaMedicaService';

const { Text } = Typography;

const NOMBRE_TIPO: Record<string, string> = {
  obstetrica: 'ecografía obstétrica fetal',
  intraparto: 'ecografía intraparto',
  ovario: 'ecografía de ovario',
  utero: 'ecografía de útero',
  ginecologica: 'ecografía ginecológica',
  no_ecografia: 'no es una ecografía',
  ilegible: 'imagen ilegible',
};

/** El rechazo que viene dentro de un error del backend (HTTP 422), si lo hay. */
export const rechazoDeError = (error: any): RechazoImagen | null => {
  const r = error?.response?.data?.rechazo;
  return r && r.codigo ? r : null;
};

/** Por qué no se analizó la imagen y qué hacer. */
export const TarjetaRechazo: React.FC<{ rechazo: RechazoImagen }> = ({ rechazo }) => (
  <Alert
    type="warning"
    showIcon
    className="ia-rechazo"
    message={<Text strong>Imagen no analizada: {rechazo.titulo}</Text>}
    description={(
      <>
        <div>{rechazo.mensaje}</div>
        <div><Text strong>Qué hacer: </Text>{rechazo.recomendacion}</div>
        {rechazo.tipo_detectado && rechazo.confianza != null && (
          <Text type="secondary">
            Detectada como {NOMBRE_TIPO[rechazo.tipo_detectado] ?? rechazo.tipo_detectado}
            {' '}({Math.round(rechazo.confianza * 100)} %)
            {rechazo.ancho_px ? ` · ${rechazo.ancho_px}×${rechazo.alto_px} px` : ''}
          </Text>
        )}
      </>
    )}
  />
);

/** Mismo rango que acepta el servicio de IA. */
export const pixelEsInvalido = (v: number | null) => v !== null && !(v >= 0.01 && v <= 2);

interface CampoPixelProps {
  id: string;
  valor: number | null;
  onChange: (v: number | null) => void;
}

/** Campo «Tamaño de píxel» con su explicación: para qué sirve y para qué NO sirve. */
export const CampoTamanoPixel: React.FC<CampoPixelProps> = ({ id, valor, onChange }) => {
  const invalido = pixelEsInvalido(valor);
  return (
    <div>
      <label htmlFor={id} className="ia-redes-etiqueta">Tamaño de píxel en mm (opcional)</label>
      {/* Sin min/max: 0 o -0,1 se cambiaban en silencio a 0,01 y se medía con ese valor (BUG-011). */}
      <InputNumber id={id} step={0.001} value={valor} placeholder="p. ej. 0.128"
        status={invalido ? 'error' : undefined} aria-invalid={invalido} aria-describedby={`${id}-ayuda`}
        onChange={(v) => onChange(v)} className="ia-ancho-completo" />
      {invalido ? (
        <p id={`${id}-ayuda`} className="ia-ayuda ia-ayuda--error" role="alert">
          Debe estar entre 0,01 y 2 mm. Corríjalo o déjelo vacío.
        </p>
      ) : (
        <p id={`${id}-ayuda`} className="ia-ayuda">Solo para dar las medidas en milímetros.</p>
      )}
      <Collapse
        ghost
        size="small"
        className="ia-ayuda-pixel"
        items={[{
          key: 'pixel',
          label: '¿Qué es el tamaño de píxel?',
          children: (
            <ul className="ia-lista-ayuda">
              <li>Es cuántos milímetros mide cada punto (píxel) de la imagen.</li>
              <li>
                <Text strong>Solo convierte las medidas de píxeles a milímetros.</Text> No mejora la imagen, no
                aumenta la resolución ni cambia lo que detecta la red.
              </li>
              <li>
                Dónde está: en un archivo DICOM se lee solo; en el ecógrafo figura como escala o «pixel spacing».
                Suele estar entre 0,05 y 0,3 mm.
              </li>
              <li>Vacío: la red igual reconoce y dibuja, pero las medidas salen en píxeles.</li>
              <li>Con un valor equivocado la medida sale equivocada; si da algo imposible, el sistema avisa.</li>
            </ul>
          ),
        }]}
      />
    </div>
  );
};
