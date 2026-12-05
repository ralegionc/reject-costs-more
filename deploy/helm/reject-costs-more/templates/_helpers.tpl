{{- define "rcm.name" -}}{{ .Release.Name }}{{- end -}}
{{- define "rcm.image" -}}{{ .root.Values.image.registry }}/rcm-{{ .component }}:{{ .root.Values.image.tag }}{{- end -}}
{{- define "rcm.labels" -}}
app.kubernetes.io/name: reject-costs-more
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}
{{- define "rcm.env" -}}
- name: DATA_DIR
  value: /data
- name: REDIS_URL
  value: {{ .Values.redisUrl | quote }}
- name: PUBLIC_URL
  value: {{ .Values.publicUrl | quote }}
- name: RUN_MIGRATIONS
  value: "false"
{{- end -}}
