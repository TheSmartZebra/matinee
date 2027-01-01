# What Matinee is built on

| Part | Used for | Licence |
|---|---|---|
| [Bandit v2](https://github.com/kwatcharasupat/bandit-v2) by K. N. Watcharasupat, C.-W. Wu and I. Orife, ["Remastering Divide and Remaster"](https://arxiv.org/abs/2407.07275), [weights](https://zenodo.org/records/12701995) | Lifting voices out of the sound | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Changed: only the speech part, converted to ONNX, stored in half precision. The changed file is under CC BY-SA 4.0 too |
| [Whisper large-v3-turbo](https://github.com/openai/whisper), [int8 copy](https://huggingface.co/Zoont/faster-whisper-large-v3-turbo-int8-ct2), [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | Hearing every word | MIT |
| [Silero VAD](https://github.com/snakers4/silero-vad) | Finding where someone talks | MIT |
| [SigLIP 2](https://huggingface.co/google/siglip2-base-patch16-224), [ONNX export](https://huggingface.co/onnx-community/siglip2-base-patch16-224-ONNX) | The fast look at pictures | Apache 2.0. Changed: stored in 8 bits by our own conversion, and only the words it needs were kept |
| [TransNet V2](https://github.com/soCzech/TransNetV2), [ONNX export](https://huggingface.co/elya5/transnetv2) | Finding camera cuts | MIT |
| [CED small](https://huggingface.co/mispeech/ced-small) by H. Dinkel and others, ["CED: Consistent ensemble distillation for audio tagging"](https://arxiv.org/abs/2308.11957), [ONNX export](https://huggingface.co/k2-fsa/sherpa-onnx-ced-small-audio-tagging-2024-04-19) | Recognising sounds | Apache 2.0 |
| [Qwen3.5 4B](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF) (optional download) | The on-device second look | Apache 2.0 |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | Running it | MIT |
| [FFmpeg](https://ffmpeg.org), [Windows and Linux build](https://github.com/BtbN/FFmpeg-Builds), [Mac build](https://ffmpeg.martin-riedl.de) with x264 and x265 | Reading and writing films. A separate program. Exact source: Windows and Linux [FFmpeg 945159fc5b](https://github.com/FFmpeg/FFmpeg/tree/945159fc5ba05803b630b64bfe62ace6d50b85ad) with [these build scripts](https://github.com/BtbN/FFmpeg-Builds/tree/c749f2e6531ef8ff4b83c5babe7af739d5243aa6); Mac [FFmpeg 8.1.2](https://ffmpeg.org/releases/ffmpeg-8.1.2.tar.xz) with [these](https://git.martin-riedl.de/ffmpeg/build-script) | GPL 3 |
| Python, NumPy, Pillow, CTranslate2, ONNX Runtime, tokenizers, tqdm, certifi (MPL 2.0) | Running it all | Their own open licences, in `licenses` and `lib/*.dist-info` |
| [PyObjC](https://github.com/ronaldoussoren/pyobjc) | The Mac window | MIT |
| [WebView2 loader](https://developer.microsoft.com/microsoft-edge/webview2/) | The Windows window | BSD 3-Clause |
| [DirectML](https://github.com/microsoft/DirectML) | Using the graphics card on Windows | Microsoft's own terms, free to redistribute |
| OpenSSL, [Vulkan loader](https://github.com/KhronosGroup/Vulkan-Loader), LLVM OpenMP, GCC's libgomp | Small libraries the above need, where a system may lack them | Apache 2.0, Apache 2.0, Apache 2.0 with LLVM exception, GPL 3 with the GCC runtime exception |
| [NSIS](https://nsis.sourceforge.io) | The Windows installer | zlib licence |
| Microsoft Visual C++ runtime | Needed by the above on Windows | Microsoft redistributable terms |

Matinee 0.1.0 for Windows and Linux used FFmpeg [aa9f7a5289](https://github.com/FFmpeg/FFmpeg/tree/aa9f7a5289e6f597d472ac07999080a699975ce7) with [these build scripts](https://github.com/BtbN/FFmpeg-Builds/tree/a205323295fe2ab7b3b7c459c73cd5b025fdce48).

Ideas came from studying [cleanflix](https://github.com/mauza/cleanflix), [FamilyFilm](https://github.com/ALNassrME/FamilyFilm), [cleanvid](https://github.com/mmguero/cleanvid), [monkeyplug](https://github.com/mmguero/monkeyplug) and [profanity-filter](https://github.com/adeel-raza/profanity-filter). No code was copied from them.
