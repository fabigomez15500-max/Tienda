import base64
import colorsys
import hashlib
import html
import json
import os
import re
import threading
import time
import uuid
import webbrowser
from datetime import date, datetime, timezone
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
from kivy.core.clipboard import Clipboard
from kivy.core.image import Image as CoreImage
from kivy.core.window import Window
from kivy.graphics import Color, Ellipse, Line, Rectangle, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget

# Archivo de texto en la web. Una APK por línea:
# Nombre | dirección | versión | descripción | paquete (o paquete/pantalla) | icono
# Opcional, en cualquier línea:  @fondo | dirección de una imagen
URL_LISTA = "https://gist.githubusercontent.com/fabigomez15500-max/9643efa21290bc24dcea552ecd0c7846/raw/apks.txt"

# Archivo de texto en la web con los usuarios. Una línea por usuario:
# usuario | clave_cifrada | fecha de alta (AAAA-MM-DD) | días | ID del equipo
# (ID del equipo: el que muestra la app en el login; * = cualquier equipo;
#  para dos equipos, dos IDs separados por coma)
# (la clave cifrada se genera con generar_usuario.py, nunca va la clave real)
URL_USUARIOS = "https://gist.githubusercontent.com/fabigomez15500-max/7d670deb389cc13769065a6928288548/raw"

# Días de acceso desde la fecha de alta del usuario (se puede cambiar por usuario)
DIAS_ACCESO = 30

# Muestra abajo, en amarillo, la última tecla/botón que le llega a la app.
# Sirve para probar el control remoto de la TV. Cuando ya ande, ponelo en False.
DEPURAR_TV = True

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


# ---------- Login ----------

def hash_clave(usuario, clave):
    """Clave cifrada (PBKDF2). El usuario hace de 'sal'."""
    sal = ("tienda:" + usuario.strip().lower()).encode("utf-8")
    return hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), sal, 100000).hex()


_ID_EQUIPO = []


def id_equipo(carpeta):
    """Código corto que identifica este celular (ANDROID_ID cifrado)."""
    if _ID_EQUIPO:
        return _ID_EQUIPO[0]
    crudo = ""
    try:
        from jnius import autoclass
        act = actividad_android()
        Secure = autoclass("android.provider.Settings$Secure")
        crudo = Secure.getString(act.getContentResolver(), Secure.ANDROID_ID) or ""
    except Exception:
        pass
    if not crudo:
        # Fuera de Android: un código al azar que se guarda en el equipo
        try:
            ruta = os.path.join(carpeta, "equipo.txt")
            if os.path.exists(ruta):
                with open(ruta, encoding="utf-8") as f:
                    crudo = f.read().strip()
            if not crudo:
                crudo = uuid.uuid4().hex
                os.makedirs(carpeta, exist_ok=True)
                with open(ruta, "w", encoding="utf-8") as f:
                    f.write(crudo)
        except Exception:
            crudo = uuid.uuid4().hex  # no coincide con nada: no entra
    _ID_EQUIPO.append(
        hashlib.sha256(("tienda-equipo:" + crudo).encode("utf-8"))
        .hexdigest()[:10].upper())
    return _ID_EQUIPO[0]


def hoy_utc():
    return datetime.now(timezone.utc).date()


def a_fecha(texto):
    try:
        return date.fromisoformat(str(texto).strip())
    except Exception:
        return None


def parsear_usuarios(texto):
    """usuario | clave_cifrada | fecha de alta AAAA-MM-DD | días | equipos
    Devuelve {usuario: (clave_cifrada, fecha_alta o None, días, {equipos})}."""
    usuarios = {}
    for linea_ in texto.splitlines():
        linea_ = linea_.strip()
        if not linea_ or linea_.startswith("#"):
            continue
        partes = [x.strip() for x in linea_.split("|")]
        if len(partes) < 2 or not partes[0] or not partes[1]:
            continue
        creado = None
        if len(partes) >= 3 and partes[2]:
            # fecha mal escrita = vencido (es más seguro que dejarlo entrar)
            creado = a_fecha(partes[2]) or date(2000, 1, 1)
        dias = DIAS_ACCESO
        if len(partes) >= 4 and partes[3].isdigit():
            dias = int(partes[3])
        equipos = set()
        if len(partes) >= 5 and partes[4]:
            equipos = {x for x in partes[4].upper().replace(" ", "").split(",") if x}
        usuarios[partes[0].lower()] = (partes[1].lower(), creado, dias, equipos)
    return usuarios


def dias_restantes(creado, dias, hoy):
    """None = sin vencimiento. 0 o menos = vencido."""
    if creado is None:
        return None
    return min(dias, dias - (hoy - creado).days)


def fecha_servidor(cabeceras):
    try:
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(cabeceras["Date"]).astimezone(timezone.utc).date()
    except Exception:
        return None


def descargar_usuarios():
    """Devuelve (usuarios, hoy). 'hoy' sale del reloj de GitHub, no del celular."""
    with urlopen(URL_USUARIOS + "?t=" + str(int(time.time())), timeout=10) as r:
        texto = r.read().decode("utf-8-sig")
        hoy = fecha_servidor(r.headers)
    return parsear_usuarios(texto), (hoy or hoy_utc())


class PantallaLogin(FloatLayout):
    def __init__(self, al_entrar, usuario="", aviso="", equipo="", **kw):
        super().__init__(**kw)
        self.al_entrar = al_entrar
        self.equipo = equipo
        self.ocupado = False

        with self.canvas.before:
            Color(*FONDO)
            self._fondo = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._act, size=self._act)

        caja = BoxLayout(orientation="vertical", spacing=dp(12),
                         size_hint=(None, None), width=min(dp(440), Window.width * 0.86),
                         height=dp(392),
                         pos_hint={"center_x": 0.5, "center_y": 0.62})

        titulo = Label(text=TITULO, font_size=sp(34), bold=True, color=BLANCO,
                       size_hint_y=None, height=dp(52))
        autor = Label(text=AUTOR, font_size=sp(15), color=CLARO,
                      size_hint_y=None, height=dp(24))
        caja.add_widget(titulo)
        caja.add_widget(autor)

        self.usuario = self._campo("Usuario", False)
        self.usuario.text = usuario
        self.clave = self._campo("Contraseña", True)
        self.usuario.bind(on_text_validate=lambda *_: setattr(self.clave, "focus", True))
        self.clave.bind(on_text_validate=self.entrar)
        caja.add_widget(self.usuario)
        caja.add_widget(self.clave)

        self.msg = Label(text=aviso, font_size=sp(14), color=ROJO if aviso else GRIS,
                         halign="center", valign="middle",
                         size_hint_y=None, height=dp(52))
        self.msg.bind(size=lambda w, v: setattr(w, "text_size", v))
        caja.add_widget(self.msg)

        self.boton = BotonRedondo(AZUL, text="Entrar", size_hint_y=None,
                                  height=dp(50))
        self.boton.bind(on_release=self.entrar)
        caja.add_widget(self.boton)

        self.id_txt = "ID de este equipo: " + equipo
        self.id_boton = BotonRedondo((1, 1, 1, 0.08), text=self.id_txt,
                                     size_hint_y=None, height=dp(38))
        self.id_boton.font_size = sp(13)
        self.id_boton.bind(on_release=self.copiar_id)
        caja.add_widget(self.id_boton)
        self.add_widget(caja)
        self.bind(width=lambda w, v: setattr(caja, "width", min(dp(440), v * 0.86)))

    def _act(self, *_):
        self._fondo.pos, self._fondo.size = self.pos, self.size

    def copiar_id(self, *_):
        try:
            Clipboard.copy(self.equipo)
            self.id_boton.text = "ID copiado"
        except Exception:
            self.id_boton.text = "No se pudo copiar"
        Clock.schedule_once(
            lambda dt: setattr(self.id_boton, "text", self.id_txt), 2)

    def _campo(self, pista, clave):
        return TextInput(hint_text=pista, password=clave, multiline=False,
                         write_tab=False, size_hint_y=None, height=dp(48),
                         font_size=sp(16), padding=[dp(14), dp(14), dp(14), dp(10)],
                         background_normal="", background_active="",
                         background_color=TARJETA, foreground_color=BLANCO,
                         hint_text_color=GRIS, cursor_color=CLARO)

    def mensaje(self, texto, color):
        self.msg.text = texto
        self.msg.color = color

    def entrar(self, *_):
        if self.ocupado:
            return
        usuario = self.usuario.text.strip().lower()
        clave = self.clave.text
        if not usuario or not clave:
            self.mensaje("Escribí usuario y contraseña", ROJO)
            return
        self.ocupado = True
        self.boton.disabled = True
        self.mensaje("Verificando...", GRIS)
        threading.Thread(target=self._verificar, args=(usuario, clave),
                         daemon=True).start()

    def _verificar(self, usuario, clave):
        try:
            usuarios, hoy = descargar_usuarios()
        except Exception:
            Clock.schedule_once(lambda dt: self._fin(
                False, "No se pudo conectar. Revisá tu conexión."))
            return
        h = hash_clave(usuario, clave)
        datos = usuarios.get(usuario)
        if not datos or datos[0] != h:
            Clock.schedule_once(lambda dt: self._fin(
                False, "Usuario o contraseña incorrectos"))
            return
        equipos = datos[3]
        if "*" not in equipos and self.equipo not in equipos:
            motivo = ("Esta cuenta es de otro equipo." if equipos
                      else "Equipo no registrado.")
            Clock.schedule_once(lambda dt: self._fin(
                False, motivo + " Pasale el ID de abajo al administrador."))
            return
        creado, dias = datos[1], datos[2]
        rest = dias_restantes(creado, dias, hoy)
        if rest is not None and rest <= 0:
            Clock.schedule_once(lambda dt: self._fin(
                False, "Tu acceso venció. Pedí que te lo renueven."))
            return
        info = {"creado": creado.isoformat() if creado else "",
                "dias": dias, "hoy": hoy.isoformat()}
        Clock.schedule_once(lambda dt: self._fin(True, "", usuario, h, info))

    def _fin(self, ok, texto, usuario="", h="", info=None):
        self.ocupado = False
        self.boton.disabled = False
        if ok:
            self.clave.text = ""
            self.al_entrar(usuario, h, info)
        else:
            self.mensaje(texto, ROJO)


# ---------- Control remoto (Android TV) ----------

class ControlRemoto:
    """Flechas para moverse, OK para tocar. El resaltado aparece recién cuando
    se usa una tecla y se esconde al tocar la pantalla, así que en el celular
    no se nota. Escucha teclado y también "joystick" (algunos controles de TV
    llegan por ahí)."""
    FLECHAS = {273: (0, 1), 274: (0, -1), 275: (1, 0), 276: (-1, 0)}
    TECLAS_OK = (13, 271, 1073741943)   # Enter, Enter del teclado numérico, Select
    SCAN_OK = (40, 88, 119)
    # Botones de "joystick" (así llegan las flechas de muchos controles de TV)
    BOTONES = {11: (0, 1), 12: (0, -1), 13: (-1, 0), 14: (1, 0)}

    def __init__(self, app):
        self.app = app
        self.actual = None
        self.visible = False
        self.t = 0
        self.etiqueta = None
        with Window.canvas.after:
            self._color = Color(1, 1, 1, 0)
            self._marco = Line(rounded_rectangle=(0, 0, 10, 10, dp(16)),
                               width=dp(2.5))
        for evento, fn in (("on_key_down", self.tecla),
                           ("on_touch_down", self.al_tocar),
                           ("on_joy_hat", self.al_hat),
                           ("on_joy_button_down", self.al_boton),
                           ("on_joy_axis", self.al_eje)):
            try:
                Window.bind(**{evento: fn})
            except Exception:
                pass
        self.cuenta = {}
        self.ultimo = "esperando una tecla..."
        self.dispositivos = ""
        self.t_texto = 0
        self.vivo = 0
        self.java_n = 0
        self.java_ultima = ""
        self.java_estado = "java: sin instalar"
        self._escucha = None
        self._sdl = None
        if DEPURAR_TV:
            self.etiqueta = Label(
                text="", font_size=sp(12), color=(1, 1, 0.4, 1),
                size_hint=(None, None),
                size=(max(dp(200), min(dp(460), Window.width - dp(16))), dp(100)),
                pos=(dp(8), dp(6)), halign="left", valign="bottom")
            self.etiqueta.bind(size=lambda w, v: setattr(w, "text_size", v))
            Clock.schedule_once(lambda dt: Window.add_widget(self.etiqueta), 0)
            self.dispositivos = self.leer_dispositivos()
            self.refrescar()
            # Contadores de todo lo que llega (se enganchan al final, así corren primero)
            for evento in ("on_key_down", "on_key_up", "on_keyboard", "on_textinput",
                           "on_joy_axis", "on_joy_ball", "on_joy_hat",
                           "on_joy_button_down", "on_joy_button_up",
                           "on_touch_down", "on_touch_move", "on_motion"):
                try:
                    Window.bind(**{evento: self._contador(evento)})
                except Exception:
                    pass
        Clock.schedule_interval(self.dibujar, 1 / 30.0)
        Clock.schedule_interval(self.latido, 1)
        Clock.schedule_once(lambda dt: self.instalar_java(), 1)

    def latido(self, dt):
        self.vivo += 1
        self.refrescar(True)

    # ----- teclas directo desde Android (para TV) -----
    def instalar_java(self):
        """Si es una TV, engancha las teclas directo en Android y le pide el
        foco a la pantalla. Sirve cuando SDL no recibe las teclas del control."""
        try:
            from jnius import autoclass, cast, PythonJavaClass, java_method
            from android.runnable import run_on_ui_thread
        except Exception:
            self.java_estado = "java: no disponible (no es Android)"
            return
        try:
            PA = autoclass("org.kivy.android.PythonActivity")
            pm = PA.mActivity.getPackageManager()
            es_tv = (pm.hasSystemFeature("android.software.leanback")
                     or pm.hasSystemFeature("android.hardware.type.television")
                     or not pm.hasSystemFeature("android.hardware.touchscreen"))
            if not es_tv:
                self.java_estado = "java: no es TV (no se usa)"
                return
            ctrl = self

            class Escucha(PythonJavaClass):
                __javainterfaces__ = ["android/view/View$OnKeyListener"]
                __javacontext__ = "app"

                @java_method("(Landroid/view/View;ILandroid/view/KeyEvent;)Z")
                def onKey(self, vista, codigo, evento):
                    return ctrl.tecla_java(vista, codigo, evento)

            self._escucha = Escucha()

            @run_on_ui_thread
            def poner():
                try:
                    capa = PA.getContentView()
                    sup = None
                    for i in range(capa.getChildCount()):
                        v = capa.getChildAt(i)
                        nombre = v.getClass().getName()
                        if "SDLSurface" in nombre or "Surface" in nombre:
                            sup = v
                            self._sdl = cast(nombre, v)
                            break
                    if sup is None:
                        self.java_estado = "java: no encontré la pantalla"
                        return
                    sup.setFocusable(True)
                    sup.setFocusableInTouchMode(True)
                    sup.requestFocus()
                    sup.setOnKeyListener(self._escucha)
                    self.java_estado = "java: listo (%s)" % nombre.split(".")[-1]
                except Exception as e:
                    self.java_estado = "java: error %s" % str(e)[:70]
            poner()
        except Exception as e:
            self.java_estado = "java: error %s" % str(e)[:70]

    def tecla_java(self, vista, codigo, evento):
        """Corre en el hilo de Android: decide rápido y pasa el trabajo a Kivy."""
        try:
            self.java_n += 1
            accion = evento.getAction()
            self.java_ultima = "codigo %s acc %s" % (codigo, accion)
            mapa = {19: (0, 1), 20: (0, -1), 21: (-1, 0), 22: (1, 0)}
            es_ok = codigo in (23, 66, 160, 96)
            if codigo in mapa or es_ok:
                if accion == 0:
                    flecha = mapa.get(codigo)
                    Clock.schedule_once(
                        lambda dt: self.accion(flecha, flecha is None, joy=True), 0)
                return True
            if self._sdl is not None:
                return bool(self._sdl.onKey(vista, codigo, evento))
        except Exception:
            pass
        return False

    # ----- depuración en pantalla -----
    def leer_dispositivos(self):
        """Nombres de las entradas que ve Android (control, teclado, mouse...)."""
        try:
            from jnius import autoclass
            ID = autoclass("android.view.InputDevice")
            res = []
            for i in ID.getDeviceIds():
                d = ID.getDevice(i)
                if d is not None:
                    res.append("%s=%s" % (d.getName(), hex(d.getSources())))
            return ", ".join(res) or "ninguna"
        except Exception:
            return "no disponible"

    def _contador(self, evento):
        def f(*a):
            self.cuenta[evento] = self.cuenta.get(evento, 0) + 1
            self.refrescar()
            return None
        return f

    def refrescar(self, forzar=False):
        if self.etiqueta is None:
            return
        ahora = time.time()
        if not forzar and ahora - self.t_texto < 0.1:
            return
        self.t_texto = ahora
        c = self.cuenta

        def n(*claves):
            return sum(c.get(k, 0) for k in claves)
        resumen = "teclas %d | joy %d | toque %d | mov %d" % (
            n("on_key_down", "on_key_up", "on_keyboard"),
            n("on_joy_axis", "on_joy_ball", "on_joy_hat",
              "on_joy_button_down", "on_joy_button_up"),
            n("on_touch_down"), n("on_motion", "on_touch_move"))
        foco = getattr(Window, "focus", "?")
        self.etiqueta.text = "Entradas: %s\n%s\n%s\nvivo %ds | foco %s | java %d (%s)\n%s" % (
            self.dispositivos, self.ultimo, resumen, self.vivo, foco,
            self.java_n, self.java_ultima, self.java_estado)

    def anotar(self, texto):
        self.ultimo = texto
        self.refrescar(True)

    def al_tocar(self, *_):
        self.visible = False
        self._color.a = 0

    # ----- entradas -----
    def tecla(self, ventana, key, scancode=None, codepoint=None, modifier=None, *a):
        self.anotar("tecla %s (scan %s)" % (key, scancode))
        flecha = self.FLECHAS.get(key)
        es_ok = key in self.TECLAS_OK or scancode in self.SCAN_OK
        if not flecha and not es_ok:
            return False
        return self.accion(flecha, es_ok)

    def al_hat(self, ventana, stick, hat, valor, *a):
        self.anotar("joystick cruz %s" % (valor,))
        try:
            x, y = valor
        except Exception:
            return
        if x or y:
            self.accion((x, y), False, joy=True)

    def al_boton(self, ventana, stick, boton, *a):
        self.anotar("joystick boton %s" % boton)
        if boton in self.BOTONES:
            self.accion(self.BOTONES[boton], False, joy=True)
        elif boton == 0:
            self.accion(None, True, joy=True)

    def al_eje(self, ventana, stick, eje, valor, *a):
        if abs(valor) > 20000:
            self.anotar("joystick eje %s = %s" % (eje, valor))

    # ----- movimiento -----
    def centro(self, w):
        x, y = w.to_window(w.x, w.y)
        return x + w.width / 2.0, y + w.height / 2.0

    def candidatos(self):
        res = []
        for w in self.app.raiz.walk(restrict=True):
            if (isinstance(w, (Button, TextInput)) and not w.disabled
                    and w.width > 1 and w.height > 1 and w.get_root_window()):
                res.append(w)
        return res

    def desprendido(self):
        return self.actual is None or self.actual.get_root_window() is None

    def accion(self, flecha, es_ok, joy=False):
        ahora = time.time()
        if ahora - self.t < 0.08:     # evita doble pulsación por dos caminos
            return True
        self.t = ahora
        cands = self.candidatos()
        if not cands:
            return False
        # ¿está escribiendo en un campo de texto?
        for w in cands:
            if isinstance(w, TextInput) and w.focus:
                self.actual = w
        if isinstance(self.actual, TextInput) and self.actual.focus:
            if flecha and flecha[0] == 0:
                self.actual.focus = False   # arriba/abajo: sale del campo
            elif joy:
                if es_ok:                   # OK: confirma lo escrito
                    self.actual.dispatch("on_text_validate")
                return True
            else:
                return False                # izquierda/derecha/OK: lo maneja el campo
        era_visible = self.visible
        self.visible = True
        if self.desprendido():
            self.actual = min(cands, key=lambda w: (-self.centro(w)[1],
                                                    self.centro(w)[0]))
            self.ver(self.actual)
            return True
        if flecha:
            self.mover(cands, *flecha)
        elif era_visible:
            self.activar()
        return True

    def mover(self, cands, dx, dy):
        cx, cy = self.centro(self.actual)
        mejor, mejor_p = None, None
        for w in cands:
            if w is self.actual:
                continue
            x, y = self.centro(w)
            ax, ay = x - cx, y - cy
            if dx:
                avance, lateral = ax * dx, abs(ay)
                # a los costados solo vale lo que está en la misma fila
                if lateral > 0.75 * max(self.actual.height, w.height):
                    continue
            else:
                avance, lateral = ay * dy, abs(ax)
            if avance < dp(4):
                continue
            puntaje = avance + 2 * lateral
            if mejor is None or puntaje < mejor_p:
                mejor, mejor_p = w, puntaje
        if mejor is not None:
            self.actual = mejor
            self.ver(mejor)

    def ver(self, w):
        """Desplaza la lista (si hace falta) para que se vea el elemento."""
        sv = getattr(self.app, "scroll", None)
        if sv is None:
            return
        dentro, tarjeta, p = False, None, w.parent
        while p is not None:
            if tarjeta is None and isinstance(p, Tarjeta):
                tarjeta = p
            if p is sv:
                dentro = True
                break
            p = p.parent
        if dentro:
            try:
                sv.scroll_to(tarjeta or w, padding=dp(20), animate=True)
            except Exception:
                pass

    def activar(self):
        w = self.actual
        if w is None or w.get_root_window() is None or w.disabled:
            return
        if isinstance(w, TextInput):
            w.focus = True
        else:
            w.trigger_action(0.1)

    def dibujar(self, dt):
        w = self.actual
        if not self.visible or w is None or w.get_root_window() is None:
            self._color.a = 0
            return
        x, y = w.to_window(w.x, w.y)
        m = dp(3)
        self._marco.rounded_rectangle = (x - m, y - m, w.width + 2 * m,
                                         w.height + 2 * m, dp(16))
        self._color.rgba = (1, 1, 1, 0.95)


# ---------- App ----------

class ApkLinks(App):
    def build(self):
        self.title = TITULO
        Window.clearcolor = FONDO
        Window.softinput_mode = "below_target"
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
        self.scroll = scroll

        self.contenido = contenido
        # En pantallas grandes (TV, tablet) el contenido no se estira de más
        contenido.size_hint_x = None
        contenido.pos_hint = {"center_x": 0.5}
        self._ancho_contenido()
        Window.bind(width=self._ancho_contenido)
        self.fondo = Fondo()
        self.raiz = FloatLayout()
        self.remoto = ControlRemoto(self)
        self.raiz.add_widget(self.fondo)
        self.entro = False
        self.login = None

        self.dias_libres = None
        self.equipo = id_equipo(self.user_data_dir)
        sesion = self.cargar_sesion()
        if sesion:
            rest = self.estado_sesion(sesion)
            if rest is not None and rest <= 0:
                self.expulsar(sesion["usuario"],
                              "Tu acceso venció. Pedí que te lo renueven.")
            else:
                # Ya había entrado antes: pasa directo y se revisa en segundo plano
                self.dias_libres = rest
                self.mostrar_tienda()
                threading.Thread(target=self.revalidar, args=(sesion,),
                                 daemon=True).start()
        else:
            self.mostrar_login()
        return self.raiz

    def _ancho_contenido(self, *_):
        self.contenido.width = min(Window.width, dp(600))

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
                            size_hint_x=None, width=dp(192))
        fila = BoxLayout(size_hint=(None, None), size=(dp(182), dp(40)),
                         spacing=dp(8))
        salir = BotonRedondo((1, 1, 1, 0.10), text="Salir",
                             size_hint=(None, None), size=(dp(64), dp(40)))
        salir.font_size = sp(14)
        salir.bind(on_release=lambda *_: self.cerrar_sesion())
        boton = BotonRedondo((1, 1, 1, 0.16), text="Actualizar",
                             size_hint=(None, None), size=(dp(110), dp(40)))
        boton.font_size = sp(14)
        boton.bind(on_release=lambda *_: self.recargar())
        fila.add_widget(salir)
        fila.add_widget(boton)
        caja.add_widget(fila)
        arriba.add_widget(caja)
        cab.add_widget(arriba)

        # Descripción y resumen, con todo el ancho
        cab.add_widget(linea(DESCRIPCION, 14, (0.85, 0.9, 1, 1), False, "top",
                             alto=44))
        self.resumen = linea("", 13, GRIS, False, "middle", alto=22)
        cab.add_widget(self.resumen)
        return cab

    def on_start(self):
        if self.entro:
            self.recargar()

    def on_pause(self):
        return True

    def on_resume(self):
        for tarjeta in list(self.lista.children):
            if isinstance(tarjeta, Tarjeta):
                tarjeta.al_volver()
        sesion = self.cargar_sesion()
        if sesion and self.entro:
            rest = self.estado_sesion(sesion)
            if rest is not None and rest <= 0:
                self.expulsar(sesion["usuario"],
                              "Tu acceso venció. Pedí que te lo renueven.")
                return
            threading.Thread(target=self.revalidar, args=(sesion,),
                             daemon=True).start()

    # ----- Sesión -----
    def archivo_sesion(self):
        return os.path.join(self.user_data_dir, "sesion.json")

    def cargar_sesion(self):
        try:
            with open(self.archivo_sesion(), encoding="utf-8") as f:
                d = json.load(f)
            if d.get("usuario") and d.get("hash"):
                return d
        except Exception:
            pass
        return None

    def guardar_sesion(self, usuario, h, info):
        try:
            os.makedirs(self.user_data_dir, exist_ok=True)
            d = dict(info or {})
            d["usuario"] = usuario
            d["hash"] = h
            with open(self.archivo_sesion(), "w", encoding="utf-8") as f:
                json.dump(d, f)
        except Exception:
            pass

    def estado_sesion(self, sesion):
        """Días que le quedan según lo guardado (sin internet).
        Usa la fecha más nueva que se conozca, así cambiar el reloj no sirve."""
        hoy = max(hoy_utc(), a_fecha(sesion.get("hoy")) or date(2000, 1, 1))
        creado = a_fecha(sesion.get("creado"))
        try:
            dias = int(sesion.get("dias", DIAS_ACCESO))
        except Exception:
            dias = DIAS_ACCESO
        return dias_restantes(creado, dias, hoy)

    def borrar_sesion(self):
        try:
            os.remove(self.archivo_sesion())
        except Exception:
            pass

    def mostrar_tienda(self):
        if self.login is not None and self.login.parent is not None:
            self.raiz.remove_widget(self.login)
        if self.contenido.parent is None:
            self.raiz.add_widget(self.contenido)
        self.entro = True

    def mostrar_login(self, usuario="", aviso=""):
        self.entro = False
        if self.contenido.parent is not None:
            self.raiz.remove_widget(self.contenido)
        if self.login is not None and self.login.parent is not None:
            self.raiz.remove_widget(self.login)
        self.login = PantallaLogin(self.login_ok, usuario, aviso, self.equipo)
        self.raiz.add_widget(self.login)

    def login_ok(self, usuario, h, info):
        self.guardar_sesion(usuario, h, info)
        self.dias_libres = dias_restantes(a_fecha(info["creado"]), info["dias"],
                                          a_fecha(info["hoy"]))
        self.mostrar_tienda()
        self.recargar()

    def cerrar_sesion(self):
        self.borrar_sesion()
        self.mostrar_login()

    def expulsar(self, usuario, aviso):
        self.borrar_sesion()
        self.mostrar_login(usuario, aviso)

    def poner_dias(self, rest):
        self.dias_libres = rest
        self.actualizar_resumen()

    def revalidar(self, sesion):
        """Si lo sacaron de la lista, le cambiaron la clave o se le acabaron
        los días, vuelve al login."""
        try:
            usuarios, hoy = descargar_usuarios()
        except Exception:
            return  # sin conexión: vale lo guardado (ya revisado al abrir)
        datos = usuarios.get(sesion["usuario"])
        if not datos or datos[0] != sesion["hash"]:
            Clock.schedule_once(lambda dt: self.expulsar(
                sesion["usuario"], "Tu acceso cambió. Volvé a entrar."))
            return
        if "*" not in datos[3] and self.equipo not in datos[3]:
            Clock.schedule_once(lambda dt: self.expulsar(
                sesion["usuario"], "Este equipo ya no está registrado para tu usuario."))
            return
        creado, dias = datos[1], datos[2]
        rest = dias_restantes(creado, dias, hoy)
        if rest is not None and rest <= 0:
            Clock.schedule_once(lambda dt: self.expulsar(
                sesion["usuario"], "Tu acceso venció. Pedí que te lo renueven."))
            return
        info = {"creado": creado.isoformat() if creado else "",
                "dias": dias, "hoy": hoy.isoformat()}

        def al_dia(dt):
            self.guardar_sesion(sesion["usuario"], sesion["hash"], info)
            self.poner_dias(rest)
        Clock.schedule_once(al_dia)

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
        d = self.dias_libres
        if d is not None:
            texto += "  ·  Acceso: %d día%s" % (d, "" if d == 1 else "s")
        self.resumen.color = NARANJA if (d is not None and d <= 5) else GRIS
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
