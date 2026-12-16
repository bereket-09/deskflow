{{/* Release-scoped name prefix, max 63 chars. */}}
{{- define "deskflow.fullname" -}}
{{- if contains .Chart.Name .Release.Name -}}
{{- .Release.Name | trunc 50 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name .Chart.Name | trunc 50 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}

{{- define "deskflow.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/part-of: deskflow
{{- end -}}

{{/* Selector labels for one component: (dict "ctx" $ "component" "web") */}}
{{- define "deskflow.selector" -}}
app.kubernetes.io/name: {{ .ctx.Chart.Name }}
app.kubernetes.io/instance: {{ .ctx.Release.Name }}
app.kubernetes.io/component: {{ .component }}
{{- end -}}

{{/* Full image reference for a Deskflow component: (dict "ctx" $ "c" .Values.web) */}}
{{- define "deskflow.image" -}}
{{- $reg := .ctx.Values.image.registry | trimSuffix "/" -}}
{{- $tag := .c.tag | default .ctx.Values.image.tag | default .ctx.Chart.AppVersion -}}
{{- if $reg -}}
{{- printf "%s/%s:%s" $reg .c.repository $tag -}}
{{- else -}}
{{- printf "%s:%s" .c.repository $tag -}}
{{- end -}}
{{- end -}}

{{- define "deskflow.secretName" -}}
{{- .Values.secrets.existingSecret | default (printf "%s-secrets" (include "deskflow.fullname" .)) -}}
{{- end -}}

{{- define "deskflow.baseUrl" -}}
{{- required "host is required, for example --set host=deskflow.example.com" .Values.host | printf "%s://%s" .Values.scheme -}}
{{- end -}}

{{/* Service hostnames of the bundled backing services. */}}
{{- define "deskflow.pgHost" -}}{{ include "deskflow.fullname" . }}-postgresql{{- end -}}
{{- define "deskflow.redisHost" -}}{{ include "deskflow.fullname" . }}-redis{{- end -}}
{{- define "deskflow.mqHost" -}}{{ include "deskflow.fullname" . }}-rabbitmq{{- end -}}
{{- define "deskflow.minioHost" -}}{{ include "deskflow.fullname" . }}-minio{{- end -}}

{{/*
A secret value that is generated once and then kept: an explicit value wins, then the value already
stored in the cluster, then a new random string. (dict "ctx" $ "key" "SECRET_KEY" "value" .Values.x "len" 50)
*/}}
{{- define "deskflow.persistentSecret" -}}
{{- if .value -}}
{{- .value -}}
{{- else -}}
{{- $existing := lookup "v1" "Secret" .ctx.Release.Namespace (printf "%s-secrets" (include "deskflow.fullname" .ctx)) -}}
{{- if and $existing $existing.data (hasKey $existing.data .key) -}}
{{- index $existing.data .key | b64dec -}}
{{- else -}}
{{- randAlphaNum (.len | default 40) -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{/* Environment shared by the API, workers and the migration job. */}}
{{- define "deskflow.apiEnv" -}}
envFrom:
  - configMapRef:
      name: {{ include "deskflow.fullname" . }}-config
  - secretRef:
      name: {{ include "deskflow.secretName" . }}
{{- end -}}

{{/* Pod scheduling fields for a component values block. */}}
{{- define "deskflow.scheduling" -}}
{{- with .nodeSelector }}
nodeSelector:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- with .tolerations }}
tolerations:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- with .affinity }}
affinity:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- end -}}
