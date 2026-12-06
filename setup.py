from setuptools import find_packages, setup

setup(
    name="autoswe",
    version="1.0.0",
    packages=find_packages(include=["autoswe*"]),
    include_package_data=True,
    package_data={"autoswe.web": ["static/*"]},
    install_requires=[
        "pydantic>=2.5.0",
        "rich>=13.7.0",
        "pytest>=8.0.0",
        "streamlit>=1.35.0",
        "python-pptx>=1.0.0",
        "fastapi>=0.115.0",
        "uvicorn>=0.30.0",
        "sqlalchemy>=2.0.0,<2.1.0",
        "httpx>=0.27.0",
        "google-genai>=0.1.1",
    ],
    entry_points={
        "console_scripts": [
            "autoswe=autoswe.cli:main",
        ],
    },
)
