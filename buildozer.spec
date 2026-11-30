[app]
title = Tienda
package.name = tienda
package.domain = org.fabi
source.dir = .
source.include_exts = py,png,jpg,kv,atlas
version = 1.0
requirements = python3,kivy==2.3.0,pyjnius,openssl,certifi
orientation = portrait
fullscreen = 0

# Permisos: internet, instalar apps, ver las apps instaladas y guardar descargas
android.permissions = INTERNET,REQUEST_INSTALL_PACKAGES,QUERY_ALL_PACKAGES,WRITE_EXTERNAL_STORAGE
android.api = 33
android.minapi = 24
android.archs = arm64-v8a
android.accept_sdk_license = True

[buildozer]
log_level = 2
warn_on_root = 1
