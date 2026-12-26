# LumaLink

Приложение для Windows для управления светодиодной RGB-лентой по Bluetooth.

- Включение, выключение, выбор цвета и регулировка яркости.
- Сохранение любимых цветов.
- Синхронизация подсветки с изображением на экране и звуком.
- Настройка цветопередачи и автоматическое подключение к ленте.

Поддерживаются Bluetooth LE-контроллеры, совместимые с ELK / Lotus Lamp.

## Установка

Скачайте архив из [последнего выпуска](https://github.com/SamolinkoD/LumaLink/releases/latest), распакуйте и запустите `LumaLink.exe`. В разделе «Устройства» найдите и подключите ленту.

Требуются Windows 10 версии 2004 или новее, Bluetooth LE и Microsoft Edge WebView2 Runtime.

## Запуск из исходников

Python 3.11–3.13:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe lumalink.py
```

Для сборки EXE установите `pyinstaller` и запустите `build.ps1`.

## Лицензия

[MIT](LICENSE). Шрифт Inter распространяется по [SIL Open Font License](web/assets/Inter-LICENSE.txt).
