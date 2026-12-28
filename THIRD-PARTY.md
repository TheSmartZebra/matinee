# What Matinee is built on

| Part | Used for | Licence |
|---|---|---|
| [HT-Demucs FT](https://github.com/facebookresearch/demucs), [ONNX export](https://huggingface.co/StemSplitio/htdemucs-ft-vocals-onnx) | Lifting voices out of the sound | MIT |
| [Whisper large-v3-turbo](https://github.com/openai/whisper), [int8 copy](https://huggingface.co/Zoont/faster-whisper-large-v3-turbo-int8-ct2), [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | Hearing every word | MIT |
| [SigLIP 2](https://huggingface.co/google/siglip2-base-patch16-224), [ONNX export](https://huggingface.co/onnx-community/siglip2-base-patch16-224-ONNX) | The fast look at pictures | Apache 2.0 |
| [TransNet V2](https://github.com/soCzech/TransNetV2), [ONNX export](https://huggingface.co/elya5/transnetv2) | Finding camera cuts | MIT |
| [CED](https://github.com/RicherMans/CED), [ONNX export](https://huggingface.co/k2-fsa/sherpa-onnx-ced-small-audio-tagging-2024-04-19) | Recognising sounds | Apache 2.0 |
| [Qwen3.5 4B](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF) (optional download) | The on-device second look | Apache 2.0 |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | Running it | MIT |
| [FFmpeg](https://ffmpeg.org), [Windows and Linux build](https://github.com/BtbN/FFmpeg-Builds), [Mac build](https://ffmpeg.martin-riedl.de) with x264 and x265 | Reading and writing films. A separate program. Exact source: Windows and Linux [FFmpeg aa9f7a5289](https://github.com/FFmpeg/FFmpeg/tree/aa9f7a5289e6f597d472ac07999080a699975ce7) with [these build scripts](https://github.com/BtbN/FFmpeg-Builds/tree/autobuild-2026-12-27-12-42); Mac [FFmpeg 8.1.2](https://ffmpeg.org/releases/ffmpeg-8.1.2.tar.xz) with [these](https://git.martin-riedl.de/ffmpeg/build-script) | GPL 3 |
| Python, NumPy, SciPy, Pillow, PyAV, CTranslate2, ONNX Runtime, tokenizers | Running it all | Their own open licences, in `lib/*.dist-info` |
| [PyObjC](https://github.com/ronaldoussoren/pyobjc) | The Mac window | MIT |
| [DirectML](https://github.com/microsoft/DirectML) | Using the graphics card on Windows | Microsoft's own terms, free to redistribute |
| Microsoft Visual C++ runtime | Needed by the above on Windows | Microsoft redistributable terms |

Ideas came from studying [cleanflix](https://github.com/mauza/cleanflix), [FamilyFilm](https://github.com/ALNassrME/FamilyFilm), [cleanvid](https://github.com/mmguero/cleanvid), [monkeyplug](https://github.com/mmguero/monkeyplug) and [profanity-filter](https://github.com/adeel-raza/profanity-filter). No code was copied from them.
