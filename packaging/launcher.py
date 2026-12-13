"""Entry point of the packaged program (PyInstaller)."""

import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from app.desktop.app import main

    main()
