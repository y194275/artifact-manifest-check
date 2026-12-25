# Third-party notices

The standalone HTML includes only the bundled SHA-256 entry point of **@noble/hashes 2.5.1**. The original MIT license is also embedded directly in the HTML, so distributing that file alone preserves the notice.

- Project: https://github.com/paulmillr/noble-hashes
- Pinned upstream tag commit: 46049eca89d373665b062ff5f28801736aa0d29c
- npm tarball: https://registry.npmjs.org/@noble/hashes/-/hashes-2.5.1.tgz
- npm tarball integrity: sha512-mhnBGOEFngMqupzVZ3fN0kiDrb5SMM9mXnG3FE4FlUSR+wRlaUr1P5GGvTc7aaiZfW5ZtDwPMILuy7IyNpIE4g==
- npm tarball SHA-256: 18479df876992847d34781934b9a516afe86288718e34b7b320fbb02a01254ce
- Embedded bundle SHA-256: 330b811dde0b4b5f5e94477e51f3bee690b98c8d13a524119f25707066529fb8
- Embedded bundle bytes: 6580
- License SHA-256: 4f221aee6e072336700c408c68ab3b96a3fc09f6aebe6f48f1bd99e5ef13faec

## Bundle reproduction

Use the exact npm archive above, verify its SHA-512 integrity before extracting, and extract the package into a directory named noble. Create a file named sha256-entry.mjs containing:

```js
export { sha256 } from "./noble/sha2.js";
```

The verified Windows build used the official @esbuild/win32-x64 0.28.2 package solely as a build tool (not shipped with the application):

- Archive: https://registry.npmjs.org/@esbuild/win32-x64/-/win32-x64-0.28.2.tgz
- Archive integrity: sha512-5ebpxr3nWMzrL/rnUI755Jkuee0bHL/Gq0WTF9lvcpv73wAp5eu8MfBUgWK9bhWvZjj7yX8etf/8tI8Ney695g==
- Archive SHA-256: 7286c3611b6f1f4c4d9ec90adcbc478407ff0d28ead96567f361d53e67613e19

Run its esbuild executable with:

```sh
esbuild sha256-entry.mjs --bundle --platform=browser --format=iife --global-name=ArtifactSHA256 --target=es2022 --minify --legal-comments=none --outfile=sha256-bundle.js
```

Compare the generated SHA-256 with the pinned bundle above. The original license is retained separately here and inside the HTML. The HTML has explicit begin/end markers around the exact bundle bytes. If changing the bundle or the surrounding scripts, review the source, update the relevant pins and regenerate the CSP hashes; run the web interoperability and browser tests before publishing. No npm installs, network access, or esbuild are needed to use the application.

The upstream project reports a third-party audit of an earlier version. This project does not claim an independent security audit of the bundled 2.5.1 release.

## Original MIT license

```text
The MIT License (MIT)

Copyright (c) 2022 Paul Miller (https://paulmillr.com)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the “Software”), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED “AS IS”, WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```
