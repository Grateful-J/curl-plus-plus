# Contributing to curl++

## Report a problem

[Open an issue](https://github.com/Grateful-J/curl-plus-plus/issues/new/choose) with a minimal example, the command you ran, and the expected and actual output. A short HTML snippet is often enough to reproduce a parsing bug.

Issues and pull requests are public. Remove cookies, tokens, private URLs, account details, and signed-in page content. Keep local snapshots in the ignored `captures/` directory.

## Make a change

Fork the repository, create a branch from `dev`, and keep the change focused. Open the pull request against `dev`. `main` holds released code and accepts changes only through pull requests with passing tests. The CLI lives in `curlpp.py`. The `curl++` executable points to that file. The macOS launcher is `Capture.command`.

Use Python 3.9 or newer. Run these checks from the repository root.

```sh
python3 -m unittest -v
bash -n Capture.command
bash -n install.sh
bash -n uninstall.sh
printf '<p>Hello from curl++</p>' | ./curl++ -
```

The tests run offline. For a new behavior, add a case to `test_curlpp.py` using a small fixture or mocked response. Keep page output on stdout and diagnostics on stderr so shell pipelines continue to work.

In your pull request, explain the change and how you tested it. If a command or flag changed, update the README and CLI help together.

## Packaging a release

1. On `dev`, update `__version__` in `curlpp.py`, the pipx URL in the README, and `CHANGELOG.md` together. Use the last number for fixes, the middle number for new features. Run the checks above.
2. Open a pull request from `dev` to `main`. Merge it with a merge commit after the tests pass.
3. Tag the merge commit, for example `git tag -a v0.1.1 -m v0.1.1`, and push the tag. Release tags can't be moved or deleted.
4. With the Python `build` package installed, run `python3 -m build` from a clean checkout of the tag. Verify the wheel with pipx.
5. Create a draft GitHub release for the tag. Attach the wheel, source archive, and a `SHA256SUMS` file, then publish it. Published files can't be replaced.
6. Fast-forward `dev` to `main`.

Update the [Homebrew formula](https://github.com/Grateful-J/homebrew-tap/blob/main/Formula/curl-plus-plus.rb) to use the published source archive and checksum. Verify with `brew test grateful-j/tap/curl-plus-plus`.
