from setuptools import setup, find_packages

with open('requirements.txt') as requirements_file:
    install_requirements = requirements_file.read().splitlines()

# 複数のパッケージをインストールできるよう、一般的な名前に変更
PACKAGE_NAME = "C_lang"

setup(
    name=PACKAGE_NAME,
    version="1.0.0",
    description="poor noob blocks-duo player package",
    author="42tokyo",
    packages=find_packages(),
    install_requires=install_requirements,
    entry_points={
        "console_scripts": [
            # ここに両方のコマンドを明記する
            f"{PACKAGE_NAME}={PACKAGE_NAME}.main:main",
        ]
    },
    classifiers=[
        'Programming Language :: Python :: 3.8',
    ]
)