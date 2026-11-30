import base64
import colorsys
import html
import json
import os
import re
import threading
import time
import webbrowser
from io import BytesIO
from urllib.request import Request, urlopen

# En Android hay que indicarle a Python dónde están los certificados para abrir https
import ssl

SSL_INFO = []


def _crear_contexto_ssl():
    ctx = ssl.create_default_context()
    try:
        import certifi
        ctx.load_verify_locations(cafile=certifi.where())
        SSL_INFO.append("certifi")
    except Exception:
        pass
    for ruta in ("/apex/com.android.conscrypt/cacerts",
                 "/system/etc/security/cacerts"):
        try:
            if os.path.isdir(ruta):
                ctx.load_verify_locations(capath=ruta)
                SSL_INFO.append("sistema")
                break
        except Exception:
            pass
    return ctx


try:
    _CTX_SSL = _crear_contexto_ssl()
    ssl._create_default_https_context = lambda *a, **k: _CTX_SSL
except Exception:
    pass

from kivy.app import App
from kivy.clock import Clock
from kivy.core.image import Image as CoreImage
from kivy.core.window import Window
from kivy.graphics import Color, Ellipse, Rectangle, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget

# Archivo de texto en la web. Una APK por línea:
# Nombre | dirección | versión | descripción | paquete (o paquete/pantalla) | icono
# Opcional, en cualquier línea:  @fondo | dirección de una imagen
URL_LISTA = "https://gist.githubusercontent.com/fabigomez15500-max/9643efa21290bc24dcea552ecd0c7846/raw/apks.txt"

# Título que se muestra arriba
TITULO = "Tienda"
AUTOR = "by Fabi"
DESCRIPCION = "Actualiza, instala y abre tus aplicaciones favoritas para ver TV."

# True = al terminar la descarga abre directamente el instalador de Android.
# (En Pydroid 3 no funciona; en la APK real sí.)
INSTALAR_DIRECTO = True

# Colores
FONDO = (0.06, 0.07, 0.12, 1)
TARJETA = (0.12, 0.14, 0.23, 0.92)
CABECERA = (0.17, 0.22, 0.45, 0.88)
BLANCO = (1, 1, 1, 1)
GRIS = (0.62, 0.67, 0.78, 1)
CLARO = (0.62, 0.78, 1, 1)
AZUL = (0.25, 0.55, 1, 1)
VERDE = (0.2, 0.78, 0.45, 1)
NARANJA = (1, 0.62, 0.15, 1)
ROJO = (1, 0.45, 0.45, 1)
AL_DIA = (0.55, 0.65, 0.85, 1)
BLOQUEADO = (0.3, 0.33, 0.42, 1)


def parsear(texto):
    apks, anterior = [], ""
    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or linea.startswith("@"):
            continue
        i = linea.find("http")
        if i == -1:
            anterior = linea  # línea con solo el nombre
            continue
        nombre = linea[:i].strip(" |:-\t") or anterior or "APK"
        partes = [x.strip() for x in linea[i:].split("|")]
        partes += [""] * (5 - len(partes))
        url, version, desc, paquete, icono = partes[:5]
        apks.append((nombre, url, version, desc, paquete, icono))
        anterior = ""
    return apks


def buscar_fondo(texto):
    """Dirección de la imagen de fondo (línea  @fondo | dirección)."""
    for linea in texto.splitlines():
        linea = linea.strip()
        if linea.lower().startswith("@fondo"):
            i = linea.find("http")
            if i != -1:
                return linea[i:].split("|")[0].strip()
    return ""


def descargar_lista():
    # El número al final evita que GitHub nos devuelva una versión vieja
    with urlopen(URL_LISTA + "?t=" + str(int(time.time())), timeout=10) as r:
        texto = r.read().decode("utf-8-sig")
    return parsear(texto), buscar_fondo(texto)


def bajar_imagen(url, listo):
    """Baja una imagen en segundo plano y llama a listo(datos, tipo)."""
    def trabajo():
        try:
            pedido = Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urlopen(pedido, timeout=15) as r:
                datos = r.read(6000000)
            ext = tipo_imagen(datos)
            if ext:
                Clock.schedule_once(lambda dt: listo(datos, ext))
        except Exception:
            pass  # si falla, queda el color liso
    threading.Thread(target=trabajo, daemon=True).start()


def tipo_imagen(datos):
    if datos[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if datos[:3] == b"\xff\xd8\xff":
        return "jpg"
    if datos[:4] == b"GIF8":
        return "gif"
    if datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return "webp"
    return None


def actividad_android():
    from jnius import autoclass
    for clase in ("org.kivy.android.PythonActivity",
                  "org.renpy.android.PythonActivity"):
        try:
            return autoclass(clase).mActivity
        except Exception:
            pass
    return None


def abrir_instalada(valor):
    """Abre la app ya instalada. Devuelve (True, "") o (False, motivo).

    `valor` puede ser solo el paquete (com.ejemplo.app) o, para más seguridad,
    paquete/pantalla (com.ejemplo.app/com.ejemplo.app.ui.Inicio).
    """
    try:
        from jnius import autoclass
        actividad = actividad_android()
        if actividad is None:
            return False, "no se pudo acceder a Android"
        Intent = autoclass("android.content.Intent")
        valor = valor.strip()

        if "/" in valor:
            # Pantalla exacta: funciona aunque Android oculte las otras apps
            paquete, clase = [x.strip() for x in valor.split("/", 1)]
            if clase.startswith("."):
                clase = paquete + clase
            intent = Intent(Intent.ACTION_MAIN)
            intent.addCategory(Intent.CATEGORY_LAUNCHER)
            intent.setClassName(paquete, clase)
        else:
            intent = actividad.getPackageManager().getLaunchIntentForPackage(valor)
            if intent is None:
                intent = Intent(Intent.ACTION_MAIN)
                intent.addCategory(Intent.CATEGORY_LAUNCHER)
                intent.setPackage(valor)
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        actividad.startActivity(intent)
        return True, ""
    except Exception as e:
        return False, str(e).strip()[:90]


def resolver_enlace(url):
    """Si es una página de MediaFire, saca el enlace directo del archivo."""
    if "mediafire.com" not in url:
        return url
    pedido = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(pedido, timeout=15) as r:
        pagina = r.read(2000000).decode("utf-8", "ignore")
    # Las páginas nuevas esconden el enlace en base64
    m = re.search(r'data-scrambled-url="([^"]+)"', pagina)
    if m:
        try:
            directo = base64.b64decode(m.group(1)).decode("utf-8").strip()
            if directo.startswith("http"):
                return directo
        except Exception:
            pass
    m = re.search(r'https?://download[^"\'\s<>]+', pagina)
    if m:
        return html.unescape(m.group(0))
    raise RuntimeError("no se encontró el enlace directo")


def iniciar_descarga(url, archivo):
    """Le pide a Android que baje el archivo a la carpeta Descargas."""
    from jnius import autoclass, cast
    actividad = actividad_android()
    Contexto = autoclass("android.content.Context")
    Uri = autoclass("android.net.Uri")
    Pedido = autoclass("android.app.DownloadManager$Request")
    Entorno = autoclass("android.os.Environment")
    dm = cast("android.app.DownloadManager",
              actividad.getSystemService(Contexto.DOWNLOAD_SERVICE))
    pedido = Pedido(Uri.parse(url))
    pedido.setTitle(archivo)
    pedido.setMimeType("application/vnd.android.package-archive")
    pedido.addRequestHeader("User-Agent", "Mozilla/5.0")
    pedido.setDestinationInExternalPublicDir(Entorno.DIRECTORY_DOWNLOADS, archivo)
    return dm, int(dm.enqueue(pedido))


def estado_descarga(dm, id_descarga):
    """Devuelve (estado, bajados, totales, motivo). Estado 8 = listo, 16 = falló."""
    from jnius import autoclass
    Consulta = autoclass("android.app.DownloadManager$Query")
    DM = autoclass("android.app.DownloadManager")
    consulta = Consulta()
    try:
        consulta.setFilterById([id_descarga])
    except Exception:
        consulta.setFilterById(id_descarga)
    cursor = dm.query(consulta)
    try:
        if not cursor.moveToFirst():
            return 0, 0, 0, 0
        estado = cursor.getInt(cursor.getColumnIndex(DM.COLUMN_STATUS))
        bajados = cursor.getLong(cursor.getColumnIndex(DM.COLUMN_BYTES_DOWNLOADED_SO_FAR))
        total = cursor.getLong(cursor.getColumnIndex(DM.COLUMN_TOTAL_SIZE_BYTES))
        razon = cursor.getInt(cursor.getColumnIndex(DM.COLUMN_REASON))
        return int(estado), int(bajados), int(total), int(razon)
    finally:
        cursor.close()


def uri_local(dm, id_descarga):
    """Dirección file:// del archivo bajado (o texto vacío)."""
    from jnius import autoclass
    Consulta = autoclass("android.app.DownloadManager$Query")
    DM = autoclass("android.app.DownloadManager")
    consulta = Consulta()
    try:
        consulta.setFilterById([id_descarga])
    except Exception:
        consulta.setFilterById(id_descarga)
    cursor = dm.query(consulta)
    try:
        if cursor.moveToFirst():
            return str(cursor.getString(cursor.getColumnIndex(DM.COLUMN_LOCAL_URI)) or "")
    finally:
        cursor.close()
    return ""


def instalar_apk(uri, accion="android.intent.action.VIEW"):
    """Abre el instalador de Android. Devuelve ("ok", detalle) o ("permiso", "")."""
    from jnius import autoclass
    actividad = actividad_android()
    Intent = autoclass("android.content.Intent")
    permiso = "?"
    try:
        # Android 8+: hay que permitir "instalar apps desconocidas" para esta app
        permitido = bool(actividad.getPackageManager().canRequestPackageInstalls())
        permiso = "sí" if permitido else "no"
        if not permitido:
            Uri = autoclass("android.net.Uri")
            ajustes = Intent("android.settings.MANAGE_UNKNOWN_APP_SOURCES",
                             Uri.parse("package:" + actividad.getPackageName()))
            actividad.startActivity(ajustes)
            return "permiso", ""
    except Exception as e:
        permiso = "sin datos: " + str(e).strip()[:40]
    intent = Intent(accion)
    intent.setDataAndType(uri, "application/vnd.android.package-archive")
    intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK)
    actividad.startActivity(intent)
    return "ok", "(permiso: %s)" % permiso


def abrir_descargas():
    from jnius import autoclass
    actividad = actividad_android()
    Intent = autoclass("android.content.Intent")
    intent = Intent("android.intent.action.VIEW_DOWNLOADS")
    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    actividad.startActivity(intent)


def app_instalada(valor):
    """True si Android confirma que la app está instalada."""
    try:
        actividad = actividad_android()
        if actividad is None:
            return False
        paquete = valor.split("/")[0].strip()
        actividad.getPackageManager().getPackageInfo(paquete, 0)
        return True
    except Exception:
        return False


def abrir_ajustes(paquete):
    """Abre la pantalla de información de la app (ahí está Desinstalar)."""
    paquete = paquete.split("/")[0].strip()
    try:
        from jnius import autoclass
        actividad = actividad_android()
        if actividad is None:
            return False
        Intent = autoclass("android.content.Intent")
        Uri = autoclass("android.net.Uri")
        Ajustes = autoclass("android.provider.Settings")
        intent = Intent(Ajustes.ACTION_APPLICATION_DETAILS_SETTINGS,
                        Uri.parse("package:" + paquete))
        actividad.startActivity(intent)
        return True
    except Exception:
        return False


# ---------- Piezas de la interfaz ----------

def linea(texto, tam, color=BLANCO, negrita=False, valign="middle", alto=None):
    """Texto alineado a la izquierda que llena su espacio."""
    lbl = Label(text=texto, font_size=sp(tam), color=color, bold=negrita,
                halign="left", valign=valign)
    lbl.bind(size=lambda w, v: setattr(w, "text_size", v))
    if alto:
        lbl.size_hint_y = None
        lbl.height = dp(alto)
    return lbl


def parrafo(texto, tam, color=BLANCO, negrita=False):
    """Texto que se ajusta al ancho y crece hacia abajo."""
    lbl = Label(text=texto, font_size=sp(tam), color=color, bold=negrita,
                halign="left", valign="top", size_hint_y=None)
    lbl.bind(width=lambda w, v: setattr(w, "text_size", (v, None)))
    lbl.bind(texture_size=lambda w, v: setattr(w, "height", v[1]))
    return lbl


class BotonRedondo(Button):
    def __init__(self, fondo, **kw):
        kw.setdefault("color", BLANCO)
        super().__init__(background_normal="", background_down="",
                         background_color=(0, 0, 0, 0), bold=True,
                         font_size=sp(16), **kw)
        self.fondo = fondo
        with self.canvas.before:
            self._c = Color(*fondo)
            self._r = RoundedRectangle(pos=self.pos, size=self.size,
                                       radius=[dp(14)])
        self.bind(pos=self._act, size=self._act, state=self._estado)

    def _act(self, *_):
        self._r.pos, self._r.size = self.pos, self.size

    def _estado(self, *_):
        c = self.fondo
        if self.state == "down":
            self._c.rgba = (c[0] * 0.7, c[1] * 0.7, c[2] * 0.7, c[3])
        else:
            self._c.rgba = c

    def poner_fondo(self, color):
        self.fondo = color
        self._estado()


class Fondo(Widget):
    """Imagen de fondo que baja de internet. Si no llega, queda el color liso."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.url = ""
        self.textura = None
        with self.canvas:
            self._c_foto = Color(1, 1, 1, 0)
            self._foto = Rectangle(pos=self.pos, size=self.size)
            self._c_velo = Color(0.03, 0.04, 0.09, 0)  # velo oscuro para que se lea
            self._velo = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._act, size=self._act)

    def _act(self, *_):
        for r in (self._foto, self._velo):
            r.pos, r.size = self.pos, self.size
        t = self.textura
        if t is not None and self.height > 0 and t.height > 0:
            asp_w = self.width / self.height
            asp_t = t.width / t.height
            if asp_w > asp_t:  # recorta arriba y abajo
                vh = asp_t / asp_w
                u0, u1, v0, v1 = 0, 1, (1 - vh) / 2, (1 + vh) / 2
            else:  # recorta a los costados
                vw = asp_w / asp_t
                u0, u1, v0, v1 = (1 - vw) / 2, (1 + vw) / 2, 0, 1
            self._foto.tex_coords = (u0, v0, u1, v0, u1, v1, u0, v1)

    def cargar(self, url):
        if url == self.url:
            return
        self.url = url
        if not url:
            self.textura = None
            self._c_foto.a = 0
            self._c_velo.a = 0
            return
        bajar_imagen(url, self._poner)

    def _poner(self, datos, ext):
        try:
            self.textura = CoreImage(BytesIO(datos), ext=ext).texture
        except Exception:
            return
        self._foto.texture = self.textura
        self._c_foto.a = 1
        self._c_velo.a = 0.55
        self._act()


class Avatar(Label):
    """Icono de la app. Muestra un círculo con la inicial hasta que llega la imagen."""

    def __init__(self, nombre, **kw):
        super().__init__(text=nombre[:1].upper(), bold=True, font_size=sp(24),
                         color=(0.08, 0.1, 0.18, 1), size_hint=(None, None),
                         size=(dp(52), dp(52)), **kw)
        tono = (sum(map(ord, nombre)) % 360) / 360
        r, g, b = colorsys.hsv_to_rgb(tono, 0.55, 0.92)
        with self.canvas.before:
            self._color = Color(r, g, b, 1)
            self._e = Ellipse(pos=self.pos, size=self.size)
        self._foto = None
        self.bind(pos=self._act, size=self._act)

    def _act(self, *_):
        self._e.pos, self._e.size = self.pos, self.size
        if self._foto is not None:
            self._foto.pos, self._foto.size = self.pos, self.size

    def cargar_icono(self, url):
        if url.startswith("http"):
            threading.Thread(target=self._bajar, args=(url,), daemon=True).start()

    def _bajar(self, url):
        try:
            pedido = Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urlopen(pedido, timeout=10) as r:
                datos = r.read(3000000)
            ext = tipo_imagen(datos)
            if ext:
                Clock.schedule_once(lambda dt: self._poner(datos, ext))
        except Exception:
            pass  # si falla, queda la inicial

    def _poner(self, datos, ext):
        try:
            textura = CoreImage(BytesIO(datos), ext=ext).texture
        except Exception:
            return
        self.text = ""
        self._color.a = 0
        with self.canvas.after:
            Color(1, 1, 1, 1)
            self._foto = RoundedRectangle(texture=textura, pos=self.pos,
                                          size=self.size, radius=[dp(12)])


class Insignia(Label):
    """Etiqueta redondeada (NUEVA / ACTUALIZACIÓN / AL DÍA)."""

    def __init__(self, **kw):
        super().__init__(font_size=sp(11), bold=True, size_hint=(None, None),
                         height=dp(26), **kw)
        with self.canvas.before:
            self._c = Color(1, 1, 1, 0.2)
            self._r = RoundedRectangle(pos=self.pos, size=self.size,
                                       radius=[dp(13)])
        self.bind(pos=self._act, size=self._act,
                  texture_size=lambda w, v: setattr(w, "width", v[0] + dp(24)))

    def _act(self, *_):
        self._r.pos, self._r.size = self.pos, self.size

    def poner(self, texto, color):
        self.text, self.color = texto, color
        self._c.rgba = (color[0], color[1], color[2], 0.2)


class Barra(Widget):
    """Barra de progreso finita."""

    def __init__(self, **kw):
        super().__init__(size_hint_y=None, height=dp(8), **kw)
        self.valor = 0
        with self.canvas:
            Color(1, 1, 1, 0.12)
            self._fondo = RoundedRectangle(pos=self.pos, size=self.size,
                                           radius=[dp(4)])
            Color(*VERDE)
            self._relleno = RoundedRectangle(pos=self.pos, size=(0, dp(8)),
                                             radius=[dp(4)])
        self.bind(pos=self._act, size=self._act)

    def _act(self, *_):
        self._fondo.pos, self._fondo.size = self.pos, self.size
        self._relleno.pos = self.pos
        self._relleno.size = (self.width * self.valor, self.height)

    def poner(self, valor):
        self.valor = max(0.0, min(1.0, valor))
        self._act()


class Tarjeta(BoxLayout):
    def __init__(self, nombre, url, version, desc, paquete, icono, vistas,
                 guardar, cambio, **kw):
        super().__init__(orientation="vertical", size_hint_y=None,
                         padding=[dp(22), dp(16), dp(16), dp(16)],
                         spacing=dp(10), **kw)
        self.bind(minimum_height=self.setter("height"))
        self.nombre, self.url, self.version = nombre, url, version
        self.paquete, self.vistas = paquete, vistas
        self.guardar, self.cambio = guardar, cambio
        self.clave = "~" + nombre  # marca: "esperando que desinstales"
        self.descargando = False   # hay una descarga en curso
        self.descargado = None     # archivo ya bajado, listo para instalar
        self.bajada = False        # la descarga terminó
        self.local = ""            # ruta del archivo bajado
        self.intentos = 0          # veces que se abrió el instalador
        self.barra = Barra()

        # Fondo redondeado + franja de color a la izquierda
        with self.canvas.before:
            Color(*TARJETA)
            self._fondo = RoundedRectangle(pos=self.pos, size=self.size,
                                           radius=[dp(20)])
            self.acento = Color(*AZUL)
            self._franja = RoundedRectangle(pos=self.pos, size=(dp(5), 10),
                                            radius=[dp(3)])
        self.bind(pos=self._act, size=self._act)

        # Fila de arriba: icono a la izquierda; a la derecha nombre (puede ocupar
        # varias líneas), versión y la insignia de estado
        col = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4))
        col.bind(minimum_height=col.setter("height"))
        col.add_widget(parrafo(nombre, 19, BLANCO, True))
        if version:
            col.add_widget(parrafo("Versión " + version, 13, GRIS))
        fila_insignia = AnchorLayout(anchor_x="left", size_hint_y=None,
                                     height=dp(26))
        self.insignia = Insignia()
        fila_insignia.add_widget(self.insignia)
        col.add_widget(fila_insignia)

        arriba = BoxLayout(size_hint_y=None, height=dp(80), spacing=dp(12))
        col.bind(height=lambda w, h: setattr(arriba, "height", max(h, dp(56))))
        cara = AnchorLayout(anchor_x="center", anchor_y="top",
                            size_hint_x=None, width=dp(52))
        avatar = Avatar(nombre)
        cara.add_widget(avatar)
        if icono:
            avatar.cargar_icono(icono)
        arriba.add_widget(cara)
        arriba.add_widget(col)
        self.add_widget(arriba)

        if desc:
            self.add_widget(parrafo(desc, 14, (0.82, 0.85, 0.92, 1)))

        self.msg = parrafo("", 13, ROJO)
        self.add_widget(self.msg)

        botones = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(10))
        self.principal = BotonRedondo(AZUL, size_hint_x=0.62)
        self.principal.bind(on_release=self.accion)
        botones.add_widget(self.principal)
        self.quitar = BotonRedondo((1, 0.4, 0.4, 0.18), text="Desinstalar",
                                   color=ROJO, size_hint_x=0.38)
        self.quitar.font_size = sp(14)
        self.quitar.bind(on_release=self.desinstalar)
        botones.add_widget(self.quitar)
        self.add_widget(botones)

        # Si Android nos deja ver que ya está instalada, arranca en "Abrir"
        if paquete and nombre not in vistas and app_instalada(paquete):
            vistas[nombre] = version
            guardar()

        self.refrescar()
        self.al_volver(False)

    def _act(self, *_):
        self._fondo.pos, self._fondo.size = self.pos, self.size
        self._franja.pos = (self.x, self.y + dp(18))
        self._franja.size = (dp(5), max(self.height - dp(36), 1))

    def al_dia(self):
        return self.nombre in self.vistas and self.vistas[self.nombre] == self.version

    def refrescar(self):
        if self.descargando:
            return
        bloqueada = False
        if self.nombre not in self.vistas:
            texto, color, boton = "NUEVA", VERDE, "Descargar"
        elif not self.al_dia():
            texto, color, boton = "ACTUALIZACIÓN", NARANJA, "Descargar"
            # Con actualización hay que desinstalar primero (si sabemos el paquete)
            bloqueada = bool(self.paquete)
        else:
            texto, color, boton = "AL DÍA", AL_DIA, "Abrir"
        self.insignia.poner(texto, color)
        self.acento.rgba = color if boton == "Descargar" else AZUL
        self.principal.text = boton
        self.principal.disabled = bloqueada
        self.principal.poner_fondo(
            BLOQUEADO if bloqueada else (color if boton == "Descargar" else AZUL))
        self.quitar.poner_fondo((1, 0.4, 0.4, 0.5) if bloqueada else (1, 0.4, 0.4, 0.18))
        if bloqueada:
            if self.vistas.get(self.clave) == "esperando":
                self.mensaje("Desinstalala y volvé a la Tienda para habilitar la descarga", VERDE)
            else:
                self.mensaje(
                    "Hay una nueva versión. Para instalarla, desinstalá la versión vieja:\n"
                    "1. Tocá Desinstalar y confirmá.\n"
                    "2. Volvé a la Tienda.\n"
                    "3. Tocá Descargar e instalá la nueva versión.", NARANJA)
        elif texto == "ACTUALIZACIÓN":
            self.mensaje("Hay una nueva versión. Desinstalá la versión vieja antes de instalarla.", NARANJA)
        else:
            self.mensaje("")

    def mensaje(self, texto, color=ROJO):
        self.msg.text, self.msg.color = texto, color

    def desinstalar(self, *_):
        if not self.paquete:
            self.mensaje("Falta el paquete en la lista")
            return
        if not abrir_ajustes(self.paquete):
            self.mensaje("No se pudo abrir los ajustes de la app")
            return
        # Quedamos esperando: al volver a la Tienda se comprueba
        self.vistas[self.clave] = "esperando"
        self.guardar()
        self.mensaje("Tocá Desinstalar en la pantalla que se abrió y después volvé a la Tienda", VERDE)

    def al_volver(self, avisar=True):
        """Se llama al volver a la Tienda: habilita la descarga si ya desinstalaste."""
        if self.vistas.get(self.clave) != "esperando":
            return
        self.vistas.pop(self.clave, None)
        if app_instalada(self.paquete):
            self.guardar()
            self.refrescar()
            self.mensaje("Todavía está instalada. Desinstalala para poder instalar la nueva.", NARANJA)
            return
        self.vistas.pop(self.nombre, None)  # ya no está instalada
        self.guardar()
        self.refrescar()
        if avisar:
            self.cambio()
        self.mensaje("Desinstalada: ya podés instalar la versión nueva", VERDE)

    def abrir_app(self, reiniciar):
        if not self.paquete:
            self.mensaje("Falta el paquete en la lista")
            return
        ok, motivo = abrir_instalada(self.paquete)
        if ok:
            self.descargado = None  # ya está instalada: no hace falta el archivo
            self.bajada = False
            return
        if reiniciar:
            # Quizás la desinstalaste: dejamos la tarjeta lista para descargar
            self.vistas.pop(self.nombre, None)
            self.guardar()
            self.refrescar()
            self.cambio()
        if self.bajada:
            self.mensaje("Todavía no está instalada. Tocá Descargar para abrir Descargas de nuevo.", NARANJA)
        else:
            self.mensaje("No se pudo abrir " + self.paquete + (": " + motivo if motivo else ""))

    def accion(self, *_):
        if self.al_dia():
            self.abrir_app(True)
            return
        self.descargar()

    # ----- Descarga e instalación dentro de la Tienda -----

    def nombre_archivo(self):
        base = re.sub(r"[^A-Za-z0-9_.-]", "_", self.nombre + "_" + (self.version or "apk"))
        return base + ".apk"

    def descargar(self):
        if self.descargando:
            return
        if self.bajada:  # ya estaba bajada: solo falta instalar
            self.instalar()
            return
        self.descargando = True
        self.principal.disabled = True
        self.principal.text = "Preparando..."
        self.principal.poner_fondo(BLOQUEADO)
        self.mensaje("Buscando el archivo...", GRIS)
        threading.Thread(target=self._resolver, daemon=True).start()

    def _resolver(self):
        try:
            directo = resolver_enlace(self.url)
        except Exception:
            directo = None
        Clock.schedule_once(lambda dt: self._empezar(directo))

    def _empezar(self, directo):
        if not directo:
            self._respaldo("No pude sacar el enlace directo")
            return
        try:
            self.dm, self.id_descarga = iniciar_descarga(directo, self.nombre_archivo())
        except Exception as e:
            self._respaldo("No se pudo iniciar la descarga: " + str(e).strip()[:80])
            return
        self._vacias = 0
        if self.barra.parent is None:
            self.add_widget(self.barra, index=1)
        self.barra.poner(0)
        self.mensaje("Descargando...", GRIS)
        Clock.schedule_interval(self._sondear, 0.5)

    def _sondear(self, dt):
        try:
            estado, bajados, total, razon = estado_descarga(self.dm, self.id_descarga)
        except Exception:
            return True
        if estado == 8:  # terminó bien
            self._quitar_barra()
            try:
                self.descargado = self.dm.getUriForDownloadedFile(self.id_descarga)
            except Exception:
                self.descargado = None
            try:
                self.local = uri_local(self.dm, self.id_descarga)
            except Exception:
                self.local = ""
            self.intentos = 0
            self.bajada = True
            self.descargando = False
            self.refrescar()
            if self.descargado is None and INSTALAR_DIRECTO:
                self._terminar_en_descargas()
            else:
                self.instalar()
            return False
        if estado == 16:  # falló
            self._respaldo("La descarga falló (código %d)" % razon)
            return False
        if estado == 0:
            self._vacias += 1
            if self._vacias == 30:
                self.mensaje("No puedo ver el avance. Si no termina, mirá la notificación de descarga.", NARANJA)
        else:
            self._vacias = 0
        if total > 0:
            fraccion = bajados / total
            self.barra.poner(fraccion)
            self.principal.text = "Descargando %d%%" % int(fraccion * 100)
        else:
            self.principal.text = "Descargando..."
        return True

    def _quitar_barra(self):
        if self.barra.parent is not None:
            self.remove_widget(self.barra)

    def _respaldo(self, motivo):
        """Si no se puede bajar adentro, se abre el enlace en el navegador (como antes)."""
        self._quitar_barra()
        self.descargando = False
        webbrowser.open(self.url)
        self.vistas[self.nombre] = self.version
        self.guardar()
        self.refrescar()
        self.cambio()
        self.mensaje(motivo + ". Se abrió el enlace en el navegador.", NARANJA)

    def _terminar_en_descargas(self, motivo=""):
        try:
            abrir_descargas()
        except Exception:
            pass
        self.mensaje((motivo + ". " if motivo else "") +
                     "Descargada. Abrí Descargas e instalala desde ahí.", NARANJA)

    def instalar(self):
        # Cada intento prueba algo distinto:
        # A = instalador normal, B = otra acción del instalador, C = abrir Descargas
        self.intentos += 1
        formas = "ABC" if INSTALAR_DIRECTO else "C"
        forma = formas[(self.intentos - 1) % len(formas)]
        archivo = os.path.basename(self.local) if self.local else self.nombre_archivo()
        try:
            if forma == "C":
                abrir_descargas()
                detalle = ""
            else:
                accion = ("android.intent.action.VIEW" if forma == "A"
                          else "android.intent.action.INSTALL_PACKAGE")
                resultado, detalle = instalar_apk(self.descargado, accion)
                if resultado == "permiso":
                    self.intentos -= 1  # este intento no cuenta: falta el permiso
                    self.mensaje("Activá \"Permitir desde esta fuente\", volvé a la Tienda y tocá Descargar de nuevo.", NARANJA)
                    return
        except Exception as e:
            self._terminar_en_descargas("No se pudo abrir el instalador: " + str(e).strip()[:80])
            return
        # El archivo se guarda hasta que la app se abra bien, por si hay que reintentar
        self.vistas[self.nombre] = self.version
        self.guardar()
        self.refrescar()
        self.cambio()
        if forma == "C":
            self.mensaje("Descargada. Abrí %s desde Descargas y tocá Instalar." % archivo, VERDE)
        else:
            self.mensaje("Se abrió el instalador (forma %s) %s. Tocá Instalar." % (forma, detalle), VERDE)


# ---------- App ----------

class ApkLinks(App):
    def build(self):
        self.title = TITULO
        Window.clearcolor = FONDO
        self.vistas = self.cargar_vistas()
        self.apks = []

        contenido = BoxLayout(orientation="vertical")
        contenido.add_widget(self.crear_cabecera())

        self.lista = BoxLayout(orientation="vertical", size_hint_y=None,
                               spacing=dp(14),
                               padding=[dp(14), dp(16), dp(14), dp(24)])
        self.lista.bind(minimum_height=self.lista.setter("height"))
        scroll = ScrollView(bar_width=dp(3))
        scroll.add_widget(self.lista)
        contenido.add_widget(scroll)

        self.fondo = Fondo()
        raiz = FloatLayout()
        raiz.add_widget(self.fondo)
        raiz.add_widget(contenido)
        return raiz

    def crear_cabecera(self):
        cab = BoxLayout(orientation="vertical", size_hint_y=None,
                        height=dp(200), spacing=dp(4),
                        padding=[dp(22), dp(30), dp(16), dp(14)])
        with cab.canvas.before:
            Color(*CABECERA)
            fondo = RoundedRectangle(pos=cab.pos, size=cab.size,
                                     radius=[0, 0, dp(28), dp(28)])
        cab.bind(pos=lambda w, v: setattr(fondo, "pos", v),
                 size=lambda w, v: setattr(fondo, "size", v))

        # Fila de arriba: título + autor, y el botón Actualizar
        arriba = BoxLayout(size_hint_y=None, height=dp(76), spacing=dp(10))
        col = BoxLayout(orientation="vertical")
        col.add_widget(linea(TITULO, 34, BLANCO, True, "bottom"))
        col.add_widget(linea(AUTOR, 15, CLARO, False, "middle", alto=24))
        arriba.add_widget(col)

        caja = AnchorLayout(anchor_x="right", anchor_y="top",
                            size_hint_x=None, width=dp(120))
        boton = BotonRedondo((1, 1, 1, 0.16), text="Actualizar",
                             size_hint=(None, None), size=(dp(110), dp(40)))
        boton.font_size = sp(14)
        boton.bind(on_release=lambda *_: self.recargar())
        caja.add_widget(boton)
        arriba.add_widget(caja)
        cab.add_widget(arriba)

        # Descripción y resumen, con todo el ancho
        cab.add_widget(linea(DESCRIPCION, 14, (0.85, 0.9, 1, 1), False, "top",
                             alto=44))
        self.resumen = linea("", 13, GRIS, False, "middle", alto=22)
        cab.add_widget(self.resumen)
        return cab

    def on_start(self):
        self.recargar()

    def on_pause(self):
        return True

    def on_resume(self):
        for tarjeta in list(self.lista.children):
            if isinstance(tarjeta, Tarjeta):
                tarjeta.al_volver()

    def recargar(self):
        self.vistas = self.cargar_vistas()
        self.aviso("Cargando...")
        self.resumen.text = ""
        threading.Thread(target=self.cargar, daemon=True).start()

    # Guarda qué versión descargaste de cada APK (en el celular)
    def archivo_vistas(self):
        return os.path.join(self.user_data_dir, "vistas.json")

    def cargar_vistas(self):
        try:
            with open(self.archivo_vistas(), encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def guardar_vistas(self):
        try:
            os.makedirs(self.user_data_dir, exist_ok=True)
            with open(self.archivo_vistas(), "w", encoding="utf-8") as f:
                json.dump(self.vistas, f)
        except Exception:
            pass

    def aviso(self, texto):
        self.lista.clear_widgets()
        self.lista.add_widget(Label(text=texto, color=GRIS, font_size=sp(16),
                                    halign="center", size_hint_y=None,
                                    height=dp(140)))

    def cargar(self):
        try:
            apks, fondo = descargar_lista()
        except Exception as e:
            detalle = type(e).__name__ + ": " + str(e)[:90] + " [" + ",".join(SSL_INFO) + "]"
            Clock.schedule_once(lambda dt: self.aviso(
                "No se pudo cargar la lista.\nRevisá tu conexión.\n(" + detalle + ")"))
            return
        Clock.schedule_once(lambda dt: self.fondo.cargar(fondo))
        Clock.schedule_once(lambda dt: self.rellenar(apks))

    def actualizar_resumen(self):
        n = len(self.apks)
        nov = sum(1 for a in self.apks if self.vistas.get(a[0]) != a[2]
                  or a[0] not in self.vistas)
        texto = "%d app%s" % (n, "" if n == 1 else "s")
        if nov:
            texto += "  ·  %d novedad%s" % (nov, "" if nov == 1 else "es")
        self.resumen.text = texto

    def rellenar(self, apks):
        self.apks = apks
        self.lista.clear_widgets()
        if not apks:
            self.aviso("La lista está vacía.")
        for nombre, url, version, desc, paquete, icono in apks:
            self.lista.add_widget(
                Tarjeta(nombre, url, version, desc, paquete, icono,
                        self.vistas, self.guardar_vistas,
                        self.actualizar_resumen))
        self.actualizar_resumen()


if __name__ == "__main__":
    ApkLinks().run()
