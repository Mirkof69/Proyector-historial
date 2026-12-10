import React, { useEffect, useState } from 'react';
import {
  Alert, Button, Card, Col, Collapse, Descriptions, Image, Progress, Radio, Row, Space, Spin, Tag, Typography, Upload,
} from 'antd';
import { InboxOutlined, ScanOutlined, WomanOutlined } from '@ant-design/icons';
import api, { API_URL } from '../../../services/api';
import type { RechazoImagen } from '../../../services/iaMedicaService';
import { mensajeDeError } from '../../../services/partoDetalleService';
import { PacienteSelect } from '../../../components/clinico/SelectoresClinicos';
import { CampoTamanoPixel, pixelEsInvalido, rechazoDeError, TarjetaRechazo } from './AyudaImagenIA';
import '../IaMedica.css';

const { Text } = Typography;

export type TareaGinecologica = 'ovario' | 'mioma' | 'ovario-pco';

interface Probabilidad { tipo?: string; categoria?: string; probabilidad: number }
interface ModeloUsado { archivo: string; dataset?: string; metricas_prueba?: Record<string, unknown> }
export interface ResultadoGinecologico {
  tarea: string;
  lesion_encontrada?: boolean;
  mioma_ubicado?: boolean;
  tipo_probable?: string;
  categoria_probable?: string;
  probabilidades?: Probabilidad[];
  malignidad?: { probabilidad: number; alarma: boolean; umbral: number;
    sensibilidad_medida?: number; especificidad_medida?: number };
  medidas?: Record<string, number | number[]>;
  hallazgos: string[];
  avisos: string[];
  superposicion_url?: string;
  modelos: ModeloUsado[];
  guardado?: boolean;
}

const TAREAS: { valor: TareaGinecologica; nombre: string; ayuda: string }[] = [
  { valor: 'ovario', nombre: 'Masa ovárica', ayuda: 'Dibuja la lesión, sugiere su tipo y avisa si parece maligna.' },
  { valor: 'mioma', nombre: 'Mioma uterino', ayuda: 'Ubica y dibuja el mioma.' },
  { valor: 'ovario-pco', nombre: 'Ovario poliquístico', ayuda: 'Normal, folículo dominante o poliquístico.' },
];

const pct = (v?: number) => (v === undefined || v === null ? '—' : `${(v * 100).toFixed(1)} %`);
const urlMedia = (url?: string) => (!url ? '' : url.startsWith('http') ? url : `${API_URL.replace(/\/api\/?$/, '')}${url}`);
const ETIQUETAS_MEDIDA: Record<string, string> = {
  lesion_ancho_mm: 'Ancho de la lesión (mm)', lesion_alto_mm: 'Alto de la lesión (mm)',
  lesion_ancho_px: 'Ancho de la lesión (px)', lesion_alto_px: 'Alto de la lesión (px)',
  ancho_mm: 'Ancho del mioma (mm)', alto_mm: 'Alto del mioma (mm)', ancho_px: 'Ancho del mioma (px)',
  alto_px: 'Alto del mioma (px)',
};

/** Qué hacer con el resultado, en una línea. */
const recomendacion = (r: ResultadoGinecologico): string => {
  if (r.malignidad?.alarma) return 'Derivar a ginecología oncológica para confirmar (marcadores y estudio dirigido).';
  if (r.tarea === 'mioma') {
    return r.mioma_ubicado ? 'Correlacionar con la clínica (sangrado, dolor) y seguimiento según tamaño.'
      : 'Si hay sospecha clínica, repetir con otro corte del útero.';
  }
  if (r.tarea === 'ovario-pco' && /poliqu/i.test(r.categoria_probable ?? '')) {
    return 'Correlacionar con los criterios de Rotterdam (ciclos, andrógenos) antes de diagnosticar SOP.';
  }
  return 'Seguimiento según criterio del especialista.';
};

/**
 * Ecografía ginecológica con redes entrenadas con datos reales (microservicio
 * de IA, app/ginecologia.py). El filtro de entrada rechaza las imágenes que no
 * son ginecológicas o no se leen, con el motivo y qué hacer. Con una paciente
 * elegida, la imagen y el análisis quedan en su historial.
 */
const EcografiaGinecologica: React.FC<{ onGuardado?: () => void }> = ({ onGuardado }) => {
  const [tarea, setTarea] = useState<TareaGinecologica>('ovario');
  const [archivo, setArchivo] = useState<File | null>(null);
  const [pixel, setPixel] = useState<number | null>(null);
  const [resultado, setResultado] = useState<ResultadoGinecologico | null>(null);
  const [rechazo, setRechazo] = useState<RechazoImagen | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [paciente, setPaciente] = useState<{ id: number; nombre: string } | null>(null);
  const [guardadoEn, setGuardadoEn] = useState<string | null>(null);
  const [vistaPrevia, setVistaPrevia] = useState('');
  const [analizando, setAnalizando] = useState(false);

  // La vista previa local del archivo se libera al cambiarla o al salir.
  useEffect(() => {
    if (!archivo) { setVistaPrevia(''); return undefined; }
    const url = URL.createObjectURL(archivo);
    setVistaPrevia(url);
    return () => URL.revokeObjectURL(url);
  }, [archivo]);

  const limpiar = () => { setResultado(null); setGuardadoEn(null); setRechazo(null); setError(null); };

  const analizar = async () => {
    if (!archivo) return;
    const datos = new FormData();
    datos.append('file', archivo);
    if (pixel && tarea !== 'ovario-pco') datos.append('tamano_pixel_mm', String(pixel));
    if (paciente) datos.append('paciente_id', String(paciente.id));
    setAnalizando(true);
    limpiar();
    try {
      const { data } = await api.post<ResultadoGinecologico>(`/ia/ginecologia/${tarea}/`, datos,
        { headers: { 'Content-Type': 'multipart/form-data' } });
      setResultado(data);
      setGuardadoEn(data.guardado && paciente ? paciente.nombre : null);
      if (data.guardado) onGuardado?.();
    } catch (e) {
      const r = rechazoDeError(e);
      if (r) setRechazo(r);
      else setError(mensajeDeError(e, 'No se pudo analizar la ecografía'));
    } finally {
      setAnalizando(false);
    }
  };

  const ayuda = TAREAS.find((t) => t.valor === tarea)?.ayuda;
  const medidas = Object.entries(resultado?.medidas ?? {}).filter(([k]) => k in ETIQUETAS_MEDIDA);

  return (
    <Card title={<span><WomanOutlined /> Ecografía ginecológica</span>}>
      <Row gutter={[16, 16]}>
        <Col xs={24} md={10} className="ia-redes-columna">
          <div>
            <span className="ia-redes-etiqueta" id="tarea-gine">¿Qué quiere analizar?</span>
            <Radio.Group
              aria-labelledby="tarea-gine"
              className="ia-opciones-verticales"
              value={tarea}
              onChange={(e) => { setTarea(e.target.value); limpiar(); }}
            >
              {TAREAS.map((t) => <Radio key={t.valor} value={t.valor}>{t.nombre}</Radio>)}
            </Radio.Group>
            <p className="ia-ayuda">{ayuda}</p>
          </div>
          <Upload.Dragger
            accept=".png,.jpg,.jpeg,.bmp,.dcm,.dicom"
            maxCount={1}
            showUploadList={false}
            beforeUpload={(f) => { setArchivo(f); limpiar(); return false; }}
          >
            <p className="ant-upload-drag-icon"><InboxOutlined /></p>
            <p className="ant-upload-text">{archivo ? archivo.name : 'Arrastre una ecografía o haga clic'}</p>
            <p className="ant-upload-hint">PNG, JPG o DICOM · máx. 10 MB</p>
          </Upload.Dragger>
          <div>
            <label htmlFor="gine-paciente" className="ia-redes-etiqueta">Paciente</label>
            <PacienteSelect
              placeholder="Buscar paciente por nombre o CI"
              value={paciente?.id}
              onChange={(id, p) => {
                setPaciente(id ? { id, nombre: p?.nombre_completo ?? `Paciente ${id}` } : null);
                setGuardadoEn(null);
              }}
            />
            <p className="ia-ayuda">
              {paciente ? 'El análisis quedará en su historial.' : 'Sin paciente se analiza pero no se guarda.'}
            </p>
          </div>
          {tarea !== 'ovario-pco' && <CampoTamanoPixel id="gine-pixel" valor={pixel} onChange={setPixel} />}
          <Button type="primary" block icon={<ScanOutlined />} loading={analizando}
            disabled={!archivo || (tarea !== 'ovario-pco' && pixelEsInvalido(pixel))} onClick={analizar}>
            Analizar
          </Button>
        </Col>
        <Col xs={24} md={14} className="ia-redes-columna">
          {vistaPrevia ? (
            <img className="ia-vista-previa" src={vistaPrevia} alt="Ecografía elegida" />
          ) : (
            <p className="ia-texto-secundario">Elija el tipo de análisis y suba una ecografía ginecológica.</p>
          )}
        </Col>
      </Row>

      <div className="ia-resultado" aria-live="polite">
        {analizando && <Spin tip="Analizando la imagen…"><div className="ia-resultado-espera" /></Spin>}
        {rechazo && <TarjetaRechazo rechazo={rechazo} />}
        {error && <Alert type="error" showIcon message="No se pudo analizar" description={error} />}
        {guardadoEn && <Alert type="success" showIcon message={`Guardado en el historial de ${guardadoEn}`} />}
        {resultado && (
          <Space direction="vertical" size="middle" className="ia-ancho-completo">
            {resultado.malignidad && (
              <Alert
                // Sin alarma no es «verde»: la red no detecta todos los carcinomas.
                type={resultado.malignidad.alarma ? 'error' : 'info'}
                showIcon
                message={resultado.malignidad.alarma
                  ? 'Alarma: rasgos compatibles con carcinoma seroso de alto grado'
                  : 'Sin alarma de malignidad (no la descarta)'}
                description={`Probabilidad ${pct(resultado.malignidad.probabilidad)} · detecta el `
                  + `${pct(resultado.malignidad.sensibilidad_medida)} de los carcinomas.`}
              />
            )}
            {resultado.hallazgos.map((h) => <Alert key={h} type="warning" showIcon message={h} />)}
            {resultado.mioma_ubicado === false && (
              <Alert type="info" showIcon message="La red no ubicó un mioma en esta imagen. Eso no descarta que lo haya." />
            )}
            {resultado.lesion_encontrada === false && (
              <Alert type="info" showIcon message="No se encontró una lesión: el tipo se calculó con la imagen entera." />
            )}
            <Alert type="info" showIcon={false} message={<><Text strong>Recomendación: </Text>{recomendacion(resultado)}</>} />

            <Row gutter={[16, 16]}>
              <Col xs={24} md={11}>
                <Image.PreviewGroup>
                  <Row gutter={8}>
                    {vistaPrevia && (
                      <Col span={12}><Text type="secondary">Original</Text><Image src={vistaPrevia} alt="Ecografía original" /></Col>
                    )}
                    {resultado.superposicion_url && (
                      <Col span={12}>
                        <Text type="secondary">Lo que vio la red</Text>
                        <Image src={urlMedia(resultado.superposicion_url)} alt="Ecografía con la lesión dibujada" />
                      </Col>
                    )}
                  </Row>
                </Image.PreviewGroup>
              </Col>
              <Col xs={24} md={13}>
                <Space direction="vertical" className="ia-ancho-completo">
                  {(resultado.tipo_probable || resultado.categoria_probable) && (
                    <div>
                      <Text type="secondary">{resultado.tipo_probable ? 'Tipo probable' : 'Resultado'}</Text>
                      <div><Tag color="blue" className="ia-etiqueta-grande">
                        {resultado.tipo_probable ?? resultado.categoria_probable}
                      </Tag></div>
                      {resultado.probabilidades?.slice(0, 3).map((p) => (
                        <div key={p.tipo ?? p.categoria}>
                          <Text>{p.tipo ?? p.categoria}</Text>
                          <Progress percent={Math.round(p.probabilidad * 1000) / 10} size="small" />
                        </div>
                      ))}
                    </div>
                  )}
                  {medidas.length > 0 && (
                    <Descriptions size="small" column={1} bordered>
                      {medidas.map(([k, v]) => (
                        <Descriptions.Item key={k} label={ETIQUETAS_MEDIDA[k]}>{String(v)}</Descriptions.Item>
                      ))}
                    </Descriptions>
                  )}
                  {resultado.avisos
                    // La tarjeta de malignidad ya dice que no hay alarma y cuántos carcinomas detecta.
                    .filter((a) => !(resultado.malignidad && a.startsWith('Sin alarma de malignidad')))
                    .map((a) => <Alert key={a} type="info" message={a} />)}
                  <Collapse ghost size="small" items={[{
                    key: 'tecnico',
                    label: 'Detalles técnicos',
                    children: (
                      <Space direction="vertical" size={4}>
                        {resultado.modelos.map((m) => (
                          <Text key={m.archivo} type="secondary"><Text strong>{m.archivo}</Text>{m.dataset ? ` · ${m.dataset}` : ''}</Text>
                        ))}
                        {resultado.malignidad?.especificidad_medida != null && (
                          <Text type="secondary">
                            Malignidad: alarma desde {pct(resultado.malignidad.umbral)}; especificidad medida{' '}
                            {pct(resultado.malignidad.especificidad_medida)}.
                          </Text>
                        )}
                      </Space>
                    ),
                  }]} />
                </Space>
              </Col>
            </Row>
          </Space>
        )}
      </div>
    </Card>
  );
};

export default EcografiaGinecologica;
