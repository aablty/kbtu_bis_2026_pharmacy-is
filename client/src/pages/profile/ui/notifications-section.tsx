import { useTranslation } from "react-i18next";
import { useSessionStore } from "@/shared/auth";
import {
  Field,
  FieldContent,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/shared/ui/field";
import { FormErrorAlert } from "@/shared/ui/form-error-alert";
import { Switch } from "@/shared/ui/switch";
import { useUpdateNotificationPrefs } from "../model/use-notification-prefs";

export function NotificationsSection() {
  const { t } = useTranslation();
  const user = useSessionStore((state) => state.user);
  const mutation = useUpdateNotificationPrefs();
  const hasPhone = !!user?.phone;

  return (
    <FieldGroup>
      <Field orientation="horizontal">
        <FieldContent>
          <FieldLabel htmlFor="notify-email">
            {t("profile.notifications.email")}
          </FieldLabel>
          <FieldDescription id="notify-email-hint">
            {t("profile.notifications.emailHint")}
          </FieldDescription>
        </FieldContent>
        <Switch
          id="notify-email"
          checked={user?.notify_email ?? false}
          disabled={mutation.isPending}
          aria-describedby="notify-email-hint"
          onCheckedChange={(checked) =>
            mutation.mutate({ notify_email: checked })
          }
        />
      </Field>
      <Field orientation="horizontal">
        <FieldContent>
          <FieldLabel htmlFor="notify-whatsapp">
            {t("profile.notifications.whatsapp")}
          </FieldLabel>
          <FieldDescription id="notify-whatsapp-hint">
            {hasPhone
              ? t("profile.notifications.whatsappHint")
              : t("profile.notifications.whatsappNeedsPhone")}
          </FieldDescription>
        </FieldContent>
        <Switch
          id="notify-whatsapp"
          checked={user?.notify_whatsapp ?? false}
          disabled={mutation.isPending || !hasPhone}
          aria-describedby="notify-whatsapp-hint"
          onCheckedChange={(checked) =>
            mutation.mutate({ notify_whatsapp: checked })
          }
        />
      </Field>
      {mutation.isError ? (
        <FormErrorAlert>{t("profile.errors.generic")}</FormErrorAlert>
      ) : null}
    </FieldGroup>
  );
}
