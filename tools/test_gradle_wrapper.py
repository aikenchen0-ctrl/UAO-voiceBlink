from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_android_project_has_reproducible_gradle_wrapper():
    wrapper_script = ROOT / "gradlew.bat"
    wrapper_jar = ROOT / "gradle" / "wrapper" / "gradle-wrapper.jar"
    wrapper_properties = ROOT / "gradle" / "wrapper" / "gradle-wrapper.properties"

    assert wrapper_script.exists()
    assert wrapper_jar.exists()
    assert wrapper_properties.exists()

    properties_text = wrapper_properties.read_text(encoding="utf-8")
    assert "distributionUrl=https\\://services.gradle.org/distributions/gradle-8.13-bin.zip" in properties_text
