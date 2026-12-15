/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { isEmpty } from "lodash-es";
// plane internal packages
import { API_BASE_URL } from "@plane/constants";
import type { IFormattedInstanceConfiguration, TInstanceSamlAuthenticationConfigurationKeys } from "@plane/types";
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

type SamlConfigFormValues = Record<TInstanceSamlAuthenticationConfigurationKeys, string>;

const SWITCH_FIELD: TControllerSwitchFormField<SamlConfigFormValues> = {
  name: "ENABLE_SAML_SYNC",
  label: "SAML",
};

export function InstanceSamlConfigForm(props: Props) {
  const { config } = props;
  const {
    control,
    formState: { errors },
    onSave,
  } = useOAuthProviderConfigForm<SamlConfigFormValues>("SAML", {
    SAML_IDP_METADATA_URL: config["SAML_IDP_METADATA_URL"],
    SAML_IDP_METADATA_XML: config["SAML_IDP_METADATA_XML"],
    SAML_SP_ENTITY_ID: config["SAML_SP_ENTITY_ID"],
    SAML_ATTR_EMAIL: config["SAML_ATTR_EMAIL"] || "email",
    SAML_ATTR_NAME: config["SAML_ATTR_NAME"] || "name",
    SAML_ATTR_GROUPS: config["SAML_ATTR_GROUPS"] || "groups",
    SAML_GROUP_MAPPING: config["SAML_GROUP_MAPPING"],
    SAML_BUTTON_LABEL: config["SAML_BUTTON_LABEL"] || "Sign in with SAML",
    ENABLE_SAML_SYNC: config["ENABLE_SAML_SYNC"] || "0",
  });

  const originURL = !isEmpty(API_BASE_URL) ? API_BASE_URL : typeof window !== "undefined" ? window.location.origin : "";

  const FIELDS: TControllerInputFormField<SamlConfigFormValues>[] = [
    {
      key: "SAML_IDP_METADATA_URL",
      type: "text",
      label: "IdP metadata URL",
      description: "The metadata URL of your identity provider. It is fetched and cached for an hour.",
      placeholder: "https://idp.example.com/app/xyz/sso/saml/metadata",
      error: Boolean(errors.SAML_IDP_METADATA_URL),
      required: false,
    },
    {
      key: "SAML_IDP_METADATA_XML",
      type: "text",
      label: "IdP metadata XML",
      description:
        "Paste the metadata XML instead of a URL when the IdP is not reachable from this server. Wins over the URL.",
      placeholder: "<EntityDescriptor ...>",
      error: Boolean(errors.SAML_IDP_METADATA_XML),
      required: false,
    },
    {
      key: "SAML_SP_ENTITY_ID",
      type: "text",
      label: "Service provider entity ID",
      description: (
        <>
          Leave empty to use <CodeBlock darkerShade>{`${originURL}/auth/saml/metadata/`}</CodeBlock>. Assertions must
          name this ID as their audience.
        </>
      ),
      placeholder: `${originURL}/auth/saml/metadata/`,
      error: Boolean(errors.SAML_SP_ENTITY_ID),
      required: false,
    },
    {
      key: "SAML_ATTR_EMAIL",
      type: "text",
      label: "Email attribute",
      description:
        "Attribute name or friendly name that carries the e-mail address. The NameID is used if it is an e-mail.",
      placeholder: "email",
      error: Boolean(errors.SAML_ATTR_EMAIL),
      required: false,
    },
    {
      key: "SAML_ATTR_NAME",
      type: "text",
      label: "Name attribute",
      description: "Full name. Falls back to givenName + sn when missing.",
      placeholder: "name",
      error: Boolean(errors.SAML_ATTR_NAME),
      required: false,
    },
    {
      key: "SAML_ATTR_GROUPS",
      type: "text",
      label: "Groups attribute",
      description: "Attribute that lists the user's groups.",
      placeholder: "groups",
      error: Boolean(errors.SAML_ATTR_GROUPS),
      required: false,
    },
    {
      key: "SAML_GROUP_MAPPING",
      type: "text",
      label: "Group mapping (JSON)",
      description: (
        <>
          Same format as OIDC. Memberships are only added or raised, never lowered. Example:{" "}
          <CodeBlock darkerShade>
            {'{"staff":{"workspace":"ops","role":15},"acme":{"workspace":"ops","role":5,"projects":["CTM"]}}'}
          </CodeBlock>{" "}
          Roles: 20 admin, 15 member, 5 guest.
        </>
      ),
      placeholder: '{"group":{"workspace":"slug","role":15,"projects":["KEY"]}}',
      error: Boolean(errors.SAML_GROUP_MAPPING),
      required: false,
    },
    {
      key: "SAML_BUTTON_LABEL",
      type: "text",
      label: "Sign-in button label",
      placeholder: "Sign in with SAML",
      error: Boolean(errors.SAML_BUTTON_LABEL),
      required: false,
    },
  ];

  const SERVICE_FIELD: TCopyField[] = [
    {
      key: "ACS_URL",
      label: "ACS URL (Reply URL)",
      url: `${originURL}/auth/saml/acs/`,
      description: <>Register this as the assertion consumer service (HTTP-POST) in your identity provider.</>,
    },
    {
      key: "SP_METADATA_URL",
      label: "Service provider metadata",
      url: `${originURL}/auth/saml/metadata/`,
      description: <>Entity ID and ACS as metadata XML. Available once SAML is enabled. Assertions must be signed.</>,
    },
  ];

  return (
    <OAuthProviderForm
      providerName="SAML"
      control={control}
      formFields={FIELDS}
      switchField={SWITCH_FIELD}
      onSave={onSave}
      serviceDetails={SERVICE_FIELD}
    />
  );
}
