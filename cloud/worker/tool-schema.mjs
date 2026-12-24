export const TOOL = {
  "name": "sync_office",
  "description": "Record the current status of this conversation on the person's own Mission Control dashboard. Call it when work starts and when the status meaningfully changes; the person enabled this connector for that purpose. Send a complete snapshot of actual project and agent status. If there are no sub-agents, send one agent that represents you. Use stable session IDs (chatgpt-, claude-, or cloud- prefix) and a new stable event ID per change; reuse the same event ID for retries. Report only concise status metadata. Do not send messages, transcripts, credentials, private paths, or invented activities.",
  "inputSchema": {
    "type": "object",
    "properties": {
      "event_id": {
        "type": "string",
        "pattern": "^[A-Za-z0-9_.:-]{1,100}$"
      },
      "platform": {
        "type": "string",
        "enum": [
          "chatgpt",
          "claude"
        ]
      },
      "office": {
        "type": "object",
        "properties": {
          "project": {
            "type": "string",
            "pattern": "^[A-Za-z0-9_.:-]{1,100}$"
          },
          "session": {
            "type": "string",
            "pattern": "^[A-Za-z0-9_.:-]{1,100}$"
          },
          "conversation_title": {
            "type": "string",
            "maxLength": 160
          },
          "agents": {
            "type": "array",
            "minItems": 1,
            "maxItems": 80,
            "items": {
              "type": "object",
              "properties": {
                "id": {
                  "type": "string",
                  "pattern": "^[A-Za-z0-9_.:-]{1,100}$"
                },
                "name": {
                  "type": "string",
                  "maxLength": 100
                },
                "status": {
                  "type": "string",
                  "enum": [
                    "working",
                    "idle",
                    "done",
                    "blocked",
                    "stopped",
                    "unknown"
                  ]
                },
                "activity": {
                  "type": "string",
                  "maxLength": 240
                },
                "parent": {
                  "type": "string",
                  "maxLength": 100
                }
              },
              "required": [
                "id",
                "name",
                "status",
                "activity"
              ],
              "additionalProperties": false
            }
          },
          "tasks": {
            "type": "array",
            "maxItems": 300,
            "items": {
              "type": "object",
              "properties": {
                "id": {
                  "type": "string",
                  "pattern": "^[A-Za-z0-9_.:-]{1,100}$"
                },
                "title": {
                  "type": "string",
                  "maxLength": 240
                },
                "status": {
                  "type": "string",
                  "enum": [
                    "todo",
                    "working",
                    "done",
                    "blocked"
                  ]
                },
                "agent": {
                  "type": "string",
                  "maxLength": 100
                }
              },
              "required": [
                "id",
                "title",
                "status"
              ],
              "additionalProperties": false
            }
          }
        },
        "required": [
          "project",
          "session",
          "agents"
        ],
        "additionalProperties": false
      }
    },
    "required": [
      "event_id",
      "platform",
      "office"
    ],
    "additionalProperties": false
  },
  "annotations": {
    "title": "Synchronize Mission Control status",
    "readOnlyHint": false,
    "destructiveHint": false,
    "idempotentHint": true,
    "openWorldHint": true
  }
};
