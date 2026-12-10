#!/usr/bin/env python3
"""Create the known historical tags; optionally publish only these tags."""
import argparse
import subprocess
import sys

HISTORY = {
    "v0.4.0": "d4ab2e3dc665336d482c44fe1abce14fff0d0906",
    "v0.5.0": "20ed16619027494a8ca352d05c8b4c1ca193f724",
    "v0.6.0": "b530cde957d2a1a07f5f1a913fdf84dadadc56c2",
    "v0.7.0": "772a0fa3dd4d66cc76153a0170aeb84e7b1e15ee",
    "v0.8.0": "a530bb0784fd25a8bcf16b6e0a9c6dd22a111698",
    "v0.9.0": "0cce4c55b1d37a45f21ebba83adc3387381a36d4",
    "v0.10.0": "0cbe837dc8f751b1d69c01b0c75d4987063c023e",
    "v0.11.0": "8152a67fd906baa48b53b53cd47655e24d892115",
    "v0.12.0": "ee108bb33df706ed0e4388990f860526374d447d",
    "v0.13.0": "e874d476ed2c214b7ab441ad20a7226f673d2f24",
    "v0.14.0": "e0cf0bf780416e2f407d5fd3ea2e08b71be10b26",
    "v0.15.0": "7fb2db70c66ea910cf183259df4b6805c76398c0",
    "v0.16.0": "e5d5b53ea6d460966aa7a2ef6b30676e5747421d",
    "v0.17.0": "97df05f1e5286fee3c0827fb26745149b1a92fda",
    "v0.18.0": "53179d428470ee5e4b49d01ac172ce2b6c6a2795",
    "v0.19.0": "0f3ec7d6c92d4551b3a2077c348d56f73bb909b3",
    "v0.20.0": "6a0eff06dd6aa8e3d9fadd1e66c8fab97004e083",
    "v0.21.0": "8f4f888df2f093209bec7cfd100265c1431a0cbf"
}


def git(*args):
    return subprocess.check_output(['git', *args], text=True).strip()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--push', action='store_true')
    a = p.parse_args()
    try:
        for name, sha in HISTORY.items():
            if git('rev-parse', '--verify', sha+'^{commit}') != sha:
                raise ValueError('Unexpected commit: '+name)
            existing = subprocess.run(['git','show-ref','--verify','--quiet','refs/tags/'+name])
            if existing.returncode == 0:
                if git('rev-parse', name+'^{commit}') != sha:
                    raise ValueError('Conflicting local tag: '+name)
            elif existing.returncode != 1:
                raise ValueError('Cannot inspect tag: '+name)
        for name, sha in HISTORY.items():
            if subprocess.run(['git','show-ref','--verify','--quiet','refs/tags/'+name]).returncode != 0:
                subprocess.check_call(['git','tag',name,sha])
            print(name, sha)
        if a.push:
            remote = git('remote','get-url','--push','origin')
            if remote not in ('https://github.com/Boubik/AirRepsFOTA.git','https://github.com/Boubik/AirRepsFOTA','git@github.com:Boubik/AirRepsFOTA.git','git@github.com:Boubik/AirRepsFOTA','ssh://git@github.com/Boubik/AirRepsFOTA.git'):
                raise ValueError('Origin is not the expected repository; refusing push')
            subprocess.check_call(['git','push','--atomic','origin', *('refs/tags/'+n for n in HISTORY)])
    except (ValueError, subprocess.CalledProcessError, OSError) as exc:
        print('ERROR:',exc,file=sys.stderr)
        return 1
    return 0

if __name__=='__main__':
    sys.exit(main())
