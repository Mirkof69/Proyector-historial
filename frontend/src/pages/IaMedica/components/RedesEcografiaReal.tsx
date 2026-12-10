import React, { useEffect, useState } from 'react';
import { Alert, Button, Card, Col, Descriptions, Row, Select, Space, Spin, Upload } from 'antd';
import { ExperimentOutlined, InboxOutlined, ScanOutlined } from '@ant-design/icons';
import {
  iaMedicaService, InformeRedesMedidas, RechazoImagen, ResultadoCircunferencia,
} from '../../../services/iaMedicaService';
import { PacienteSelect } from '../../../components/clinico/SelectoresClinicos';
import { InformeAnalisisContenido } from './InformeAnalisisModal';
import { CampoTamanoPixel, pixelEsInvalido, rechazoDeError, TarjetaRechazo } from './AyudaImagenIA';
import '../IaMedica.css';

/**
 * Ecografía obstétrica con las redes entrenadas con ecografías reales.
 * 1. El filtro de entrada revisa la imagen (¿es obstétrica?, ¿se lee?); si no
 *    corresponde, se dice por qué y qué hacer, y la imagen NO se guarda.
 * 2. Un solo análisis: plano anatómico → red de ese plano → medidas, con el
 *    cribado de anomalías cerebrales en los cortes de la cabeza.
 * 3. Con el tamaño de píxel y un corte de cabeza, la red de regresión (HC18)
 *    da una segunda estimación de la circunferencia cefálica.
 * Con una paciente elegida, la imagen y el análisis quedan en su historial.
 */

const mensajeDeError = (error: any): string =>
  error?.response?.data?.error || error?.message || 'Error desconocido';

const TarjetaRegresion: React.FC<{ r: ResultadoCircunferencia }> = ({ r }) => (
  <Descriptions size="small" bordered column={1} title="Segunda estimación (red de regresión)">
    <Descriptions.Item label="Circunferencia cefálica">
      {r.circunferencia_cefalica_mm.toFixed(1)} mm ± {r.margen_mm}
    </Descriptions.Item>
    {r.edad_gestacional_semanas != null && (
      <Descriptions.Item label="Edad gestacional">{r.edad_gestacional_semanas.toFixed(1)} semanas</Descriptions.Item>
    )}
  </Descriptions>
);

/** Una imagen ya guardada (p. ej. de la ficha de una ecografía). */
export interface ImagenGuardada {
  url: string;
  nombre: string;
}

interface RedesEcografiaRealProps {
  /** Si se pasan, se analizan estas imágenes en vez de pedir que se suba una. */
  imagenes?: ImagenGuardada[];
  /** Un análisis quedó en el historial de una paciente. */
  onGuardado?: () => void;
}

/** Descarga una imagen protegida de /media/ (con la cookie de sesión) como File. */
const descargarComoArchivo = async (img: ImagenGuardada): Promise<File> => {
  const respuesta = await fetch(img.url, { credentials: 'include' });
  if (!respuesta.ok) throw new Error(`No se pudo leer la imagen (HTTP ${respuesta.status})`);
  const blob = await respuesta.blob();
  // El nombre del archivo (con su extensión) sale de la URL: el servicio de IA
  // valida la extensión, y el título de la imagen no la tiene.
  const archivo = new URL(img.url, window.location.href).pathname.split('/').pop() || 'imagen.png';
  return new File([blob], archivo, { type: blob.type || 'image/png' });
};

const RedesEcografiaReal: React.FC<RedesEcografiaRealProps> = ({ imagenes, onGuardado }) => {
  const [archivo, setArchivo] = useState<File | null>(null);
  const [elegida, setElegida] = useState(0);
  const [tamanoPixel, setTamanoPixel] = useState<number | null>(null);
  const pixelInvalido = pixelEsInvalido(tamanoPixel);
  const [regresion, setRegresion] = useState<ResultadoCircunferencia | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [rechazo, setRechazo] = useState<RechazoImagen | null>(null);
  const [analizando, setAnalizando] = useState(false);
  const [informe, setInforme] = useState<InformeRedesMedidas | null>(null);
  const [paciente, setPaciente] = useState<{ id: number; nombre: string } | null>(null);
  // Volver a analizar el mismo archivo no debe subir otra copia a su historial.
  const [imagenSubida, setImagenSubida] = useState<number | null>(null);
  const [guardadoEn, setGuardadoEn] = useState<string | null>(null);
  const [vistaPrevia, setVistaPrevia] = useState('');

  const guardadas = imagenes ?? [];
  const usaGuardadas = guardadas.length > 0;

  // La vista previa local del archivo se libera al cambiarla o al salir.
  useEffect(() => {
    if (!archivo) return undefined;
    const url = URL.createObjectURL(archivo);
    setVistaPrevia(url);
    return () => URL.revokeObjectURL(url);
  }, [archivo]);

  const limpiar = () => {
    setRegresion(null); setError(null); setRechazo(null); setInforme(null); setGuardadoEn(null);
  };
  const ficheroElegido = async (): Promise<File> =>
    (usaGuardadas ? descargarComoArchivo(guardadas[elegida]) : Promise.resolve(archivo as File));

  /** Deja la imagen en el historial de la paciente elegida y devuelve su id. */
  const guardarImagen = async (fichero: File): Promise<number | null> => {
    if (usaGuardadas || !paciente) return null;
    if (imagenSubida) return imagenSubida;
    const datos = new FormData();
    datos.append('imagen', fichero);
    datos.append('paciente', String(paciente.id));
    datos.append('tipo_imagen', 'eco_2d');
    const { id } = await iaMedicaService.uploadImagen(datos);
    setImagenSubida(id);
    return id;
  };

  const analizar = async () => {
    if (!archivo && !usaGuardadas) return;
    setAnalizando(true);
    limpiar();
    try {
      const fichero = await ficheroElegido();
      // Primero el filtro: una imagen que no corresponde no se guarda en el historial.
      const revision = await iaMedicaService.revisarImagen(fichero, 'obstetrica', 'fetal');
      if (!revision.aceptada) {
        setRechazo(revision as RechazoImagen);
        return;
      }
      const idImagen = await guardarImagen(fichero);
      const rInforme = idImagen
        ? await iaMedicaService.analyzeWithAI(undefined, String(idImagen), tamanoPixel)
        : await iaMedicaService.analyzeWithAI(fichero, undefined, tamanoPixel);
      setInforme(rInforme.ai_analysis);
      if (rInforme.guardado && paciente) {
        setGuardadoEn(paciente.nombre);
        onGuardado?.();
      }
      if (tamanoPixel && rInforme.ai_analysis.plano?.plano === 'cerebro fetal') {
        setRegresion(await iaMedicaService.medirCircunferencia(fichero, tamanoPixel).catch(() => null));
      }
    } catch (e: any) {
      const r = rechazoDeError(e);
      if (r) setRechazo(r);
      else setError(mensajeDeError(e));
    } finally {
      setAnalizando(false);
    }
  };

  const urlImagen = usaGuardadas ? guardadas[elegida]?.url : vistaPrevia;

  return (
    <Card
      title={<span><ExperimentOutlined /> Redes entrenadas con ecografías reales</span>}
    >
      <Row gutter={[16, 16]}>
        <Col xs={24} md={10} className="ia-redes-columna">
          {usaGuardadas ? (
            <div>
              <label htmlFor="imagen-guardada" className="ia-redes-etiqueta">Imagen de la ecografía</label>
              <Select id="imagen-guardada" value={elegida} className="ia-ancho-completo"
                onChange={(v) => { setElegida(v); limpiar(); }}
                options={guardadas.map((g, i) => ({ value: i, label: g.nombre }))} />
            </div>
          ) : (
          <div>
            <Upload.Dragger
              accept=".png,.jpg,.jpeg,.bmp,.tif,.dcm,.dicom"
              maxCount={1}
              showUploadList={false}
              beforeUpload={(f) => { setArchivo(f); setImagenSubida(null); limpiar(); return false; }}
            >
              <p className="ant-upload-drag-icon"><InboxOutlined /></p>
              <p className="ant-upload-text">{archivo ? archivo.name : 'Arrastre una ecografía o haga clic'}</p>
              <p className="ant-upload-hint">PNG, JPG o DICOM · máx. 10 MB</p>
            </Upload.Dragger>
          </div>
          )}
          {!usaGuardadas && (
            <div>
              <label htmlFor="analisis-paciente" className="ia-redes-etiqueta">Paciente</label>
              <PacienteSelect
                placeholder="Buscar paciente por nombre o CI"
                value={paciente?.id}
                onChange={(id, p) => {
                  setPaciente(id ? { id, nombre: p?.nombre_completo ?? `Paciente ${id}` } : null);
                  setImagenSubida(null);
                  setGuardadoEn(null);
                }}
              />
              <p className="ia-ayuda">
                {paciente ? 'El análisis quedará en su historial.' : 'Sin paciente se analiza pero no se guarda.'}
              </p>
            </div>
          )}
          <CampoTamanoPixel id="tamano-pixel" valor={tamanoPixel} onChange={setTamanoPixel} />
          <Space direction="vertical" className="ia-ancho-completo">
            <Button type="primary" block icon={<ScanOutlined />} disabled={(!archivo && !usaGuardadas) || pixelInvalido}
              loading={analizando} onClick={analizar}>
              Analizar
            </Button>
          </Space>
        </Col>
        <Col xs={24} md={14} className="ia-redes-columna">
          {urlImagen ? (
            <img className="ia-vista-previa" src={urlImagen} alt="Ecografía elegida" />
          ) : (
            <p className="ia-texto-secundario">
              Suba una ecografía obstétrica. La red reconoce el plano, dibuja las estructuras y mide.
            </p>
          )}
        </Col>
      </Row>
      <div className="ia-resultado" aria-live="polite">
        {analizando && <Spin tip="Analizando la imagen…"><div className="ia-resultado-espera" /></Spin>}
        {rechazo && <TarjetaRechazo rechazo={rechazo} />}
        {error && <Alert type="error" showIcon message="No se pudo analizar" description={error} />}
        {guardadoEn && <Alert type="success" showIcon message={`Guardado en el historial de ${guardadoEn}`} />}
        {informe && <InformeAnalisisContenido informe={informe} imagenUrl={urlImagen} />}
        {regresion && <TarjetaRegresion r={regresion} />}
      </div>
    </Card>
  );
};

export default RedesEcografiaReal;
