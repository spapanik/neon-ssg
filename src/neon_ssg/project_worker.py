"""Internal entry point for commands delegated into the project environment."""

from neon_ssg.__main__ import main

if __name__ == "__main__":
    main(worker=True)
