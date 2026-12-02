"""Build the road network once: copy agent/ to build/ and run the agent's own build.sh there.

build.sh turns the OpenStreetMap extract shipped with the agent (roads.osm.xml.gz,
taken 2026-10-17) into a SUMO network of central Indianapolis, exactly as the
platform does when it builds the agent. No download: the extract is in the folder.
Needs a POSIX shell (`sh`): Linux/macOS, Git Bash on Windows, or the Docker image.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC, BUILD = os.path.join(HERE, "agent"), os.path.join(HERE, "build")


def main():
    if os.path.exists(os.path.join(BUILD, "roads.net.xml")) and "--force" not in sys.argv:
        print("build/roads.net.xml already exists (use --force to rebuild)")
        return
    shutil.rmtree(BUILD, ignore_errors=True)
    shutil.copytree(SRC, BUILD)
    env = dict(os.environ)
    # build.sh calls `python`; make it this interpreter (the one with SUMO installed).
    bindir = os.path.dirname(sys.executable)
    env["PATH"] = bindir + os.pathsep + env.get("PATH", "")
    sh = shutil.which("sh") or shutil.which("bash")
    if not sh:
        sys.exit("No POSIX shell found. On Windows install Git for Windows, or use the Docker image.")
    print("building the road network (about a minute)...", flush=True)
    subprocess.run([sh, "build.sh"], cwd=BUILD, env=env, check=True)
    print("done:", os.path.join(BUILD, "roads.net.xml"))


if __name__ == "__main__":
    main()
