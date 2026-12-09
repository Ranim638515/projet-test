"""Point d'entrée compatible `npm run generate` vers l'orchestrateur multi-agents."""

import sys
from orchestrator import main

if __name__ == "__main__":
    if len(sys.argv) == 1:
        sys.argv.append("generate")
    elif sys.argv[1] not in ("list", "generate", "run-url", "heal", "-h", "--help"):
        sys.argv.insert(1, "generate")
    raise SystemExit(main())
