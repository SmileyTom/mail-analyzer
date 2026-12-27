"""Builds the shortcut that hands files from the share menu of a phone or tablet to Shuttle.

    python tools/make_shortcut.py

Writes src/mailanalyzer/web/static/shortcut/shuttle-<lang>.shortcut. Runs on macOS only: the Shortcuts
app takes signed files only, and the signing tool ("shortcuts sign") is part of macOS. The file holds no
address and no password – whoever adds the shortcut is asked once for the set-up code from
Settings → Devices ("https://host#password").
"""
from __future__ import annotations

import plistlib
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "src" / "mailanalyzer" / "web" / "static" / "shortcut"
OBJ = "\ufffc"            # where a variable stands in a text

TEXTS = {
    "de": {"whom": "An wen?", "code": "Einrichtungscode aus Einstellungen → Geräte → „Kurzbefehl hinzufügen“"},
    "en": {"whom": "To whom?", "code": "Set-up code from Settings → Devices → “Add a shortcut”"},
}


def uid() -> str:
    return str(uuid.uuid4()).upper()


def var(name: str) -> dict:
    return {"Type": "Variable", "VariableName": name}


def out(u: str, name: str) -> dict:
    return {"Type": "ActionOutput", "OutputUUID": u, "OutputName": name}


def attach(value: dict) -> dict:
    return {"Value": value, "WFSerializationType": "WFTextTokenAttachment"}


def text(*parts) -> dict:
    """Plain strings and variables, mixed into one text."""
    s, at = "", {}
    for p in parts:
        if isinstance(p, str):
            s += p
        else:
            at["{%d, 1}" % len(s)] = p
            s += OBJ
    return {"Value": {"string": s, "attachmentsByRange": at}, "WFSerializationType": "WFTextTokenString"}


def item(prop: str, info: str) -> dict:
    """A property of the file the loop is at."""
    return {"Type": "Variable", "VariableName": "Repeat Item", "Aggrandizements": [
        {"Type": "WFPropertyVariableAggrandizement", "PropertyName": prop, "PropertyUserInfo": info}]}


def action(kind: str, **params) -> dict:
    return {"WFWorkflowActionIdentifier": "is.workflow.actions." + kind, "WFWorkflowActionParameters": params}


def call(u: str, method: str, *url, **more) -> dict:
    headers = {"Value": {"WFDictionaryFieldValueItems": [{
        "WFItemType": 0, "WFKey": text("Authorization"), "WFValue": text("Bearer ", var("Key"))}]},
        "WFSerializationType": "WFDictionaryFieldValue"}
    return action("downloadurl", UUID=u, WFURL=text(*url), WFHTTPMethod=method, ShowHeaders=True,
                  WFHTTPHeaders=headers, **more)


def value(u: str, key: str, source: dict) -> dict:
    return action("getvalueforkey", UUID=u, WFDictionaryKey=key, WFInput=attach(source))


def workflow(lang: str) -> dict:
    t = TEXTS[lang]
    code, parts, first, last, people, choose, pick = (uid() for _ in range(7))
    opened, token, sent, said, loop, named = (uid() for _ in range(6))
    actions = [
        action("gettext", UUID=code, WFTextActionText=""),                       # 0: the import question fills it
        action("text.split", UUID=parts, WFTextSeparator="Custom", WFTextCustomSeparator="#",
               text=attach(out(code, "Text"))),
        action("getitemfromlist", UUID=first, WFItemSpecifier="First Item", WFInput=attach(out(parts, "Split Text"))),
        action("setvariable", WFVariableName="Address", WFInput=attach(out(first, "Item from List"))),
        action("getitemfromlist", UUID=last, WFItemSpecifier="Last Item", WFInput=attach(out(parts, "Split Text"))),
        action("setvariable", WFVariableName="Key", WFInput=attach(out(last, "Item from List"))),
        call(people, "GET", var("Address"), "/shuttle/in/people"),
        value(choose, "choose", out(people, "Contents of URL")),
        action("choosefromlist", UUID=pick, WFChooseFromListActionPrompt=t["whom"],
               WFInput=attach(out(choose, "Dictionary Value"))),
        call(opened, "POST", var("Address"), "/shuttle/in/open?to=", out(pick, "Chosen Item")),
        value(token, "t", out(opened, "Contents of URL")),
        action("setvariable", WFVariableName="Transfer", WFInput=attach(out(token, "Dictionary Value"))),
        action("repeat.each", GroupingIdentifier=loop, WFControlFlowMode=0, WFInput=attach({"Type": "ExtensionInput"})),
        action("urlencode", UUID=named, WFEncodeMode="Encode",
               WFInput=text(item("Name", "WFItemName"), ".", item("File Extension", "WFFileExtensionProperty"))),
        call(uid(), "POST", var("Address"), "/shuttle/in/files?t=", var("Transfer"), "&name=", out(named, "URL Encoded Text"),
             WFHTTPBodyType="File", WFRequestVariable=attach(var("Repeat Item"))),
        action("repeat.each", GroupingIdentifier=loop, WFControlFlowMode=2),
        call(sent, "POST", var("Address"), "/shuttle/in/send?t=", var("Transfer")),
        value(said, "text", out(sent, "Contents of URL")),
        action("notification", WFNotificationActionTitle="Shuttle",
               WFNotificationActionBody=text(out(said, "Dictionary Value"))),
    ]
    return {
        "WFWorkflowClientVersion": "2607.0.3",
        "WFWorkflowMinimumClientVersion": 900,
        "WFWorkflowMinimumClientVersionString": "900",
        "WFWorkflowIcon": {"WFWorkflowIconStartColor": 463140863, "WFWorkflowIconGlyphNumber": 59511},
        "WFWorkflowTypes": ["ActionExtension"],
        "WFWorkflowInputContentItemClasses": ["WFImageContentItem", "WFPhotoMediaContentItem", "WFAVAssetContentItem",
                                              "WFGenericFileContentItem", "WFPDFContentItem"],
        "WFWorkflowOutputContentItemClasses": [],
        "WFWorkflowHasShortcutInputVariables": True,
        "WFWorkflowHasOutputFallback": False,
        "WFWorkflowNoInputBehavior": {"Name": "WFWorkflowNoInputBehaviorAskForInput",
                                      "Parameters": {"ItemClass": "WFPhotoMediaContentItem"}},
        "WFWorkflowImportQuestions": [{"ActionIndex": 0, "Category": "Parameter", "ParameterKey": "WFTextActionText",
                                       "DefaultValue": "", "Text": t["code"]}],
        "WFWorkflowActions": actions,
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for lang in TEXTS:
            plain = Path(tmp) / f"{lang}.shortcut"
            with plain.open("wb") as f:
                plistlib.dump(workflow(lang), f, fmt=plistlib.FMT_BINARY)
            target = OUT / f"shuttle-{lang}.shortcut"
            done = subprocess.run(["shortcuts", "sign", "--mode", "anyone", "--input", str(plain), "--output", str(target)],
                                  capture_output=True, text=True)
            if done.returncode != 0 or not target.exists():
                print(done.stderr.strip() or "signing failed", file=sys.stderr)
                return 1
            print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
