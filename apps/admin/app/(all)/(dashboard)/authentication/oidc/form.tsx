/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { isEmpty } from "lodash-es";
// plane internal packages
import { API_BASE_URL } from "@plane/constants";
import type { IFormattedInstanceConfiguration, TInstanceOidcAuthenticationConfigurationKeys } from "@plane/types";
// components
import { CodeBlock } from "@/components/common/code-block";
import type { TControllerInputFormField } from "@/components/common/controller-input";
import type { TControllerSwitchFormField } from "@/components/common/controller-switch";
import type { TCopyField } from "@/components/common/copy-field";
import { OAuthProviderForm } from "@/components/authentication/oauth-provider-form";
// hooks
import { useOAuthProviderConfigForm } from "@/hooks/use-oauth-provider-config-form";

type Props = {
  config: IFormattedInstanceConfiguration;
};

type OidcConfigFormValues = Record<TInstanceOidcAuthenticationConfigurationKeys, string>;

const SWITCH_FIELD: TControllerSwitchFormField<OidcConfigFormValues> = {
  name: "ENABLE_OIDC_SYNC",
  label: "OIDC",
};

export function InstanceOidcConfigForm(props: Props) {
  const { config } = props;
  const {
    control,
    formState: { errors },
    onSave,
  } = useOAuthProviderConfigForm<OidcConfigFormValues>("OIDC", {
    OIDC_ISSUER: config["OIDC_ISSUER"],
    OIDC_CLIENT_ID: config["OIDC_CLIENT_ID"],
    OIDC_CLIENT_SECRET: config["OIDC_CLIENT_SECRET"],
    OIDC_SCOPES: config["OIDC_SCOPES"] || "openid email profile",
    OIDC_GROUPS_CLAIM: config["OIDC_GROUPS_CLAIM"] || "groups",
    OIDC_GROUP_MAPPING: config["OIDC_GROUP_MAPPING"],
    OIDC_BUTTON_LABEL: config["OIDC_BUTTON_LABEL"] || "Single sign-on",
    ENABLE_OIDC_SYNC: config["ENABLE_OIDC_SYNC"] || "0",
  });

  const originURL = !isEmpty(API_BASE_URL) ? API_BASE_URL : typeof window !== "undefined" ? window.location.origin : "";

  const FIELDS: TControllerInputFormField<OidcConfigFormValues>[] = [
    {
      key: "OIDC_ISSUER",
      type: "text",
      label: "Issuer URL",
      description: (
        <>
          The URL that serves <CodeBlock darkerShade>/.well-known/openid-configuration</CodeBlock>. Keycloak:
          https://host/realms/NAME. Azure AD: https://login.microsoftonline.com/TENANT/v2.0. Google:
          https://accounts.google.com.
        </>
      ),
      placeholder: "https://sso.example.com/realms/company",
      error: Boolean(errors.OIDC_ISSUER),
      required: true,
    },
    {
      key: "OIDC_CLIENT_ID",
      type: "text",
      label: "Client ID",
      placeholder: "plane",
      error: Boolean(errors.OIDC_CLIENT_ID),
      required: true,
    },
    {
      key: "OIDC_CLIENT_SECRET",
      type: "password",
      label: "Client secret",
      placeholder: "",
      error: Boolean(errors.OIDC_CLIENT_SECRET),
      required: true,
    },
    {
      key: "OIDC_SCOPES",
      type: "text",
      label: "Scopes",
      description: "Add a groups scope here if your provider needs one to release group claims.",
      placeholder: "openid email profile",
      error: Boolean(errors.OIDC_SCOPES),
      required: false,
    },
    {
      key: "OIDC_GROUPS_CLAIM",
      type: "text",
      label: "Groups claim",
      description: "Name of the ID token claim that lists the user's groups.",
      placeholder: "groups",
      error: Boolean(errors.OIDC_GROUPS_CLAIM),
      required: false,
    },
    {
      key: "OIDC_GROUP_MAPPING",
      type: "text",
      label: "Group mapping (JSON)",
      description: (
        <>
          Maps provider groups to access. Memberships are only added or raised, never lowered. Example:{" "}
          <CodeBlock darkerShade>
            {'{"staff":{"workspace":"ops","role":15},"acme":{"workspace":"ops","role":5,"projects":["CTM"]}}'}
          </CodeBlock>{" "}
          Roles: 20 admin, 15 member, 5 guest.
        </>
      ),
      placeholder: '{"group":{"workspace":"slug","role":15,"projects":["KEY"]}}',
      error: Boolean(errors.OIDC_GROUP_MAPPING),
      required: false,
    },
    {
      key: "OIDC_BUTTON_LABEL",
      type: "text",
      label: "Sign-in button label",
      placeholder: "Single sign-on",
      error: Boolean(errors.OIDC_BUTTON_LABEL),
      required: false,
    },
  ];

  const SERVICE_FIELD: TCopyField[] = [
    {
      key: "Callback_URI",
      label: "Redirect URI",
      url: `${originURL}/auth/oidc/callback/`,
      description: <>Register this as a valid redirect URI for the client in your identity provider.</>,
    },
  ];

  return (
    <OAuthProviderForm
      providerName="OIDC"
      control={control}
      formFields={FIELDS}
      switchField={SWITCH_FIELD}
      onSave={onSave}
      serviceDetails={SERVICE_FIELD}
    />
  );
}
