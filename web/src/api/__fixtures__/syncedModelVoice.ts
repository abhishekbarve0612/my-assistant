// Recorded from backend effc1e7 with disposable demo data, no credentials, and a mocked Ollama probe.
// Contract evidence only; availability/prices are fixture values, not a live provider check.
export const syncedModelVoice = {
  "catalog": {
    "mode": "demo",
    "models": [
      {
        "id": "ollama-qwen3-8b",
        "label": "Qwen3 8B (local)",
        "tier": "free",
        "provider": "ollama",
        "provider_name": "Ollama (local)",
        "local": true,
        "tools": true,
        "available": false,
        "unavailable_reason": "Ollama doesn't have qwen3:8b: run `ollama pull qwen3:8b`.",
        "price": {
          "input_usd_per_mtok": "0",
          "output_usd_per_mtok": "0"
        }
      },
      {
        "id": "ollama-qwen3-4b",
        "label": "Qwen3 4B (local)",
        "tier": "free",
        "provider": "ollama",
        "provider_name": "Ollama (local)",
        "local": true,
        "tools": true,
        "available": false,
        "unavailable_reason": "Ollama doesn't have qwen3:4b: run `ollama pull qwen3:4b`.",
        "price": {
          "input_usd_per_mtok": "0",
          "output_usd_per_mtok": "0"
        }
      },
      {
        "id": "gemini-flash-lite",
        "label": "Gemini Flash-Lite",
        "tier": "free",
        "provider": "gemini",
        "provider_name": "Google Gemini",
        "local": false,
        "tools": true,
        "available": false,
        "unavailable_reason": "Set GEMINI_API_KEY in .env to use Gemini Flash-Lite.",
        "price": {
          "input_usd_per_mtok": "0",
          "output_usd_per_mtok": "0"
        }
      },
      {
        "id": "groq-gpt-oss",
        "label": "GPT-OSS 120B (Groq)",
        "tier": "free",
        "provider": "groq",
        "provider_name": "Groq",
        "local": false,
        "tools": true,
        "available": false,
        "unavailable_reason": "Set GROQ_API_KEY in .env to use GPT-OSS 120B (Groq).",
        "price": {
          "input_usd_per_mtok": "0",
          "output_usd_per_mtok": "0"
        }
      },
      {
        "id": "groq-qwen",
        "label": "Qwen 3.8 27B (Groq)",
        "tier": "free",
        "provider": "groq",
        "provider_name": "Groq",
        "local": false,
        "tools": true,
        "available": false,
        "unavailable_reason": "Set GROQ_API_KEY in .env to use Qwen 3.8 27B (Groq).",
        "price": {
          "input_usd_per_mtok": "0",
          "output_usd_per_mtok": "0"
        }
      },
      {
        "id": "openrouter-gemma",
        "label": "Gemma 4 31B (OpenRouter)",
        "tier": "free",
        "provider": "openrouter",
        "provider_name": "OpenRouter",
        "local": false,
        "tools": false,
        "available": false,
        "unavailable_reason": "Set OPENROUTER_API_KEY in .env to use Gemma 4 31B (OpenRouter).",
        "price": {
          "input_usd_per_mtok": "0",
          "output_usd_per_mtok": "0"
        }
      },
      {
        "id": "claude-haiku",
        "label": "Claude Haiku",
        "tier": "premium",
        "provider": "anthropic",
        "provider_name": "Anthropic",
        "local": false,
        "tools": true,
        "available": false,
        "unavailable_reason": "Set ANTHROPIC_API_KEY in .env to use Claude Haiku.",
        "price": {
          "input_usd_per_mtok": "0.1",
          "output_usd_per_mtok": "0.5"
        }
      },
      {
        "id": "claude-sonnet",
        "label": "Claude Sonnet",
        "tier": "premium",
        "provider": "anthropic",
        "provider_name": "Anthropic",
        "local": false,
        "tools": true,
        "available": false,
        "unavailable_reason": "Set ANTHROPIC_API_KEY in .env to use Claude Sonnet.",
        "price": {
          "input_usd_per_mtok": "2.0",
          "output_usd_per_mtok": "10.0"
        }
      },
      {
        "id": "gpt-6-luna",
        "label": "GPT-6 Luna",
        "tier": "premium",
        "provider": "openai",
        "provider_name": "OpenAI",
        "local": false,
        "tools": true,
        "available": false,
        "unavailable_reason": "Set OPENAI_API_KEY in .env to use GPT-6 Luna.",
        "price": {
          "input_usd_per_mtok": "0.1",
          "output_usd_per_mtok": "0.5"
        }
      },
      {
        "id": "gpt-5-nano",
        "label": "GPT-5 Nano",
        "tier": "premium",
        "provider": "openai",
        "provider_name": "OpenAI",
        "local": false,
        "tools": true,
        "available": false,
        "unavailable_reason": "Set OPENAI_API_KEY in .env to use GPT-5 Nano.",
        "price": {
          "input_usd_per_mtok": "0.05",
          "output_usd_per_mtok": "0.4"
        }
      }
    ]
  },
  "model": {
    "mode": "demo",
    "primary": {
      "chosen": null,
      "default": "claude-sonnet",
      "model": {
        "id": "claude-sonnet",
        "label": "Claude Sonnet",
        "tier": "premium",
        "provider": "anthropic",
        "provider_name": "Anthropic",
        "local": false,
        "tools": true,
        "available": false,
        "unavailable_reason": "Set ANTHROPIC_API_KEY in .env to use Claude Sonnet.",
        "price": {
          "input_usd_per_mtok": "2.0",
          "output_usd_per_mtok": "10.0"
        }
      },
      "serving": null,
      "fallback": null
    },
    "stages": {
      "background": {
        "id": "claude-sonnet",
        "label": "Claude Sonnet",
        "tier": "premium",
        "provider": "anthropic",
        "provider_name": "Anthropic",
        "local": false,
        "tools": true,
        "available": false,
        "unavailable_reason": "Set ANTHROPIC_API_KEY in .env to use Claude Sonnet.",
        "price": {
          "input_usd_per_mtok": "2.0",
          "output_usd_per_mtok": "10.0"
        }
      },
      "light": {
        "id": "claude-sonnet",
        "label": "Claude Sonnet",
        "tier": "premium",
        "provider": "anthropic",
        "provider_name": "Anthropic",
        "local": false,
        "tools": true,
        "available": false,
        "unavailable_reason": "Set ANTHROPIC_API_KEY in .env to use Claude Sonnet.",
        "price": {
          "input_usd_per_mtok": "2.0",
          "output_usd_per_mtok": "10.0"
        }
      },
      "policies": {}
    }
  },
  "voice": {
    "server": {
      "configured": false,
      "reachable": false,
      "voices": [],
      "fallback": "browser"
    },
    "settings": {
      "enabled": false,
      "voice": null,
      "speed": 1.0,
      "auto_read": false,
      "language": null
    }
  }
};
