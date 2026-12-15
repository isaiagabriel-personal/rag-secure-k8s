{{/*
Bucăți de reguli de rețea folosite de mai multe poduri (networkpolicy.yaml).
*/}}

{{/* Ieșirea spre Postgres: podul din namespace pe Mac, subrețeaua lui în Azure. */}}
{{- define "rag.networkpolicy.postgres-egress" -}}
- to:
    {{- if .Values.networkPolicy.local }}
    - podSelector:
        matchLabels:
          app: postgres
    {{- else }}
    - ipBlock:
        cidr: {{ required "networkPolicy.postgresCidr lipseste" .Values.networkPolicy.postgresCidr }}
    {{- end }}
  ports:
    - { protocol: TCP, port: 5432 }
{{- end }}

{{/*
Ieșirea spre internet doar pe HTTPS (443), fără adresele private: un pod
care iese pe aici nu ajunge la celelalte poduri din cluster.
*/}}
{{- define "rag.networkpolicy.internet-https" -}}
- to:
    - ipBlock:
        cidr: 0.0.0.0/0
        except: [10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16]
  ports:
    - { protocol: TCP, port: 443 }
{{- end }}

{{/* Ieșirile comune lui api și worker. */}}
{{- define "rag.networkpolicy.backend-egress" -}}
{{ include "rag.networkpolicy.postgres-egress" . }}
- to:
    - podSelector:
        matchLabels:
          app: rabbitmq
  ports:
    - { protocol: TCP, port: 5672 }
- to:
    - podSelector:
        matchLabels:
          app: embed
  ports:
    - { protocol: TCP, port: 8080 }
{{- if .Values.networkPolicy.local }}
- to:
    - podSelector:
        matchLabels:
          app: azurite
  ports:
    - { protocol: TCP, port: 10000 }
{{- else }}
{{- /*
În Azure, stocarea Blob și Entra ID (de unde Workload Identity ia tokenul)
au adrese publice care se schimbă; regulile Kubernetes nu știu nume de
domenii, deci ieșirea rămâne deschisă spre internet pe HTTPS.
*/}}
{{ include "rag.networkpolicy.internet-https" . }}
{{- end }}
{{- end }}
