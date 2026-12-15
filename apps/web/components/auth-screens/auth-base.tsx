/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import React from "react";
import { observer } from "mobx-react";
import { AuthRoot } from "@/components/account/auth-forms/auth-root";
import { SignInShell } from "@/components/branding/sign-in-showcase";
import { useApplySignInLook, useSignInLook } from "@/components/branding/use-sign-in-look";
import type { EAuthModes } from "@/helpers/authentication.helper";
import { AuthSwitchLink } from "./header";

type AuthBaseProps = {
  authType: EAuthModes;
};

/** Sign-in and sign-up pages, in the look an instance admin chose (Branding settings). */
export const AuthBase = observer(function AuthBase({ authType }: AuthBaseProps) {
  const look = useSignInLook();
  useApplySignInLook(look);
  return (
    <SignInShell look={look} action={<AuthSwitchLink type={authType} />}>
      <AuthRoot authMode={authType} />
    </SignInShell>
  );
});
