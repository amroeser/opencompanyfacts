from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..models.ai_settings_in_provider import AiSettingsInProvider
from ..types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union

if TYPE_CHECKING:
  from ..models.ai_settings_in_features_type_0 import AiSettingsInFeaturesType0





T = TypeVar("T", bound="AiSettingsIn")



@_attrs_define
class AiSettingsIn:
    """ 
        Attributes:
            provider (AiSettingsInProvider):
            model (Union[None, Unset, str]):
            cheap_model (Union[None, Unset, str]):
            base_url (Union[None, Unset, str]):
            api_key (Union[None, Unset, str]): New key (stored encrypted). Omit to keep the stored key.
            clear_key (Union[Unset, bool]):  Default: False.
            features (Union['AiSettingsInFeaturesType0', None, Unset]):
            monthly_token_budget (Union[None, Unset, int]):
            allow_byok (Union[Unset, bool]):  Default: True.
     """

    provider: AiSettingsInProvider
    model: Union[None, Unset, str] = UNSET
    cheap_model: Union[None, Unset, str] = UNSET
    base_url: Union[None, Unset, str] = UNSET
    api_key: Union[None, Unset, str] = UNSET
    clear_key: Union[Unset, bool] = False
    features: Union['AiSettingsInFeaturesType0', None, Unset] = UNSET
    monthly_token_budget: Union[None, Unset, int] = UNSET
    allow_byok: Union[Unset, bool] = True
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.ai_settings_in_features_type_0 import AiSettingsInFeaturesType0
        provider = self.provider.value

        model: Union[None, Unset, str]
        if isinstance(self.model, Unset):
            model = UNSET
        else:
            model = self.model

        cheap_model: Union[None, Unset, str]
        if isinstance(self.cheap_model, Unset):
            cheap_model = UNSET
        else:
            cheap_model = self.cheap_model

        base_url: Union[None, Unset, str]
        if isinstance(self.base_url, Unset):
            base_url = UNSET
        else:
            base_url = self.base_url

        api_key: Union[None, Unset, str]
        if isinstance(self.api_key, Unset):
            api_key = UNSET
        else:
            api_key = self.api_key

        clear_key = self.clear_key

        features: Union[None, Unset, dict[str, Any]]
        if isinstance(self.features, Unset):
            features = UNSET
        elif isinstance(self.features, AiSettingsInFeaturesType0):
            features = self.features.to_dict()
        else:
            features = self.features

        monthly_token_budget: Union[None, Unset, int]
        if isinstance(self.monthly_token_budget, Unset):
            monthly_token_budget = UNSET
        else:
            monthly_token_budget = self.monthly_token_budget

        allow_byok = self.allow_byok


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "provider": provider,
        })
        if model is not UNSET:
            field_dict["model"] = model
        if cheap_model is not UNSET:
            field_dict["cheap_model"] = cheap_model
        if base_url is not UNSET:
            field_dict["base_url"] = base_url
        if api_key is not UNSET:
            field_dict["api_key"] = api_key
        if clear_key is not UNSET:
            field_dict["clear_key"] = clear_key
        if features is not UNSET:
            field_dict["features"] = features
        if monthly_token_budget is not UNSET:
            field_dict["monthly_token_budget"] = monthly_token_budget
        if allow_byok is not UNSET:
            field_dict["allow_byok"] = allow_byok

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.ai_settings_in_features_type_0 import AiSettingsInFeaturesType0
        d = dict(src_dict)
        provider = AiSettingsInProvider(d.pop("provider"))




        def _parse_model(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        model = _parse_model(d.pop("model", UNSET))


        def _parse_cheap_model(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        cheap_model = _parse_cheap_model(d.pop("cheap_model", UNSET))


        def _parse_base_url(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        base_url = _parse_base_url(d.pop("base_url", UNSET))


        def _parse_api_key(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        api_key = _parse_api_key(d.pop("api_key", UNSET))


        clear_key = d.pop("clear_key", UNSET)

        def _parse_features(data: object) -> Union['AiSettingsInFeaturesType0', None, Unset]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                features_type_0 = AiSettingsInFeaturesType0.from_dict(data)



                return features_type_0
            except: # noqa: E722
                pass
            return cast(Union['AiSettingsInFeaturesType0', None, Unset], data)

        features = _parse_features(d.pop("features", UNSET))


        def _parse_monthly_token_budget(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        monthly_token_budget = _parse_monthly_token_budget(d.pop("monthly_token_budget", UNSET))


        allow_byok = d.pop("allow_byok", UNSET)

        ai_settings_in = cls(
            provider=provider,
            model=model,
            cheap_model=cheap_model,
            base_url=base_url,
            api_key=api_key,
            clear_key=clear_key,
            features=features,
            monthly_token_budget=monthly_token_budget,
            allow_byok=allow_byok,
        )


        ai_settings_in.additional_properties = d
        return ai_settings_in

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
