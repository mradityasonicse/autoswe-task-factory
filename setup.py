from setuptools import setup, find_packages

setup(
    name="autoswe",
    version="1.0.0",
    packages=find_packages(),
    include_package_data=True,
    install_requires=[
        "pydantic>=2.5.0",
        "rich>=13.7.0",
        "pytest>=8.0.0",
        "streamlit>=1.35.0",
        "python-pptx>=1.0.0",
    ],
    entry_points={
        "console_scripts": [
            "autoswe=autoswe.cli:main",
        ],
    },
)
