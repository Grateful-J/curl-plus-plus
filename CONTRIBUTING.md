# Contributing to curl++

## Report a problem

[Open an issue](https://github.com/Grateful-J/curl-plus-plus/issues/new/choose) with a minimal example, the command you ran, and the expected and actual output. A short HTML snippet is often enough to reproduce a parsing bug.

Issues and pull requests are public. Remove cookies, tokens, private URLs, account details, and signed-in page content. Keep local snapshots in the ignored `captures/` directory.

## Make a change

Fork the repository, create a branch, and keep the change focused. The CLI lives in `curlpp.py`. The `curl++` executable points to that file. The macOS launcher is `Capture.command`.

Use Python 3.9 or newer. Run these checks from the repository root.

```sh
python3 -m unittest -v
bash -n Capture.command
printf '<p>Hello from curl++</p>' | ./curl++ -
```

The tests run offline. For a new behavior, add a case to `test_curlpp.py` using a small fixture or mocked response. Keep page output on stdout and diagnostics on stderr so shell pipelines continue to work.

In your pull request, explain the change and how you tested it. If a command or flag changed, update the README and CLI help together.

## Packaging a release

The CLI and wheel both use `__version__` in `curlpp.py`. Update that value, the pipx URL in the README, and the release notes together. Run the checks above. The installation tests exercise a temporary home directory.

With the Python `build` package installed, run `python3 -m build` from a clean checkout. Verify the wheel with pipx. For a tagged release, attach the wheel, source archive, and their SHA-256 checksums to the matching GitHub release. Update the [Homebrew formula](https://github.com/Grateful-J/homebrew-tap/blob/main/Formula/curl-plus-plus.rb) to use the published source archive and checksum. Verify with `brew test grateful-j/tap/curl-plus-plus`.
