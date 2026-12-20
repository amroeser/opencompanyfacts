from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from dateutil.parser import isoparse
from typing import cast
from typing import cast, Union
import datetime

if TYPE_CHECKING:
  from ..models.saved_search_params import SavedSearchParams





T = TypeVar("T", bound="SavedSearch")



@_attrs_define
class SavedSearch:
    """ 
        Attributes:
            id (str):
            name (str):
            kind (str):
            params (SavedSearchParams):
            saved_at (datetime.datetime):
            api_version (Union[None, str]):
            api_path (str):
            web_path (str):
     """

    id: str
    name: str
    kind: str
    params: 'SavedSearchParams'
    saved_at: datetime.datetime
    api_version: Union[None, str]
    api_path: str
    web_path: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.saved_search_params import SavedSearchParams
        id = self.id

        name = self.name

        kind = self.kind

        params = self.params.to_dict()

        saved_at = self.saved_at.isoformat()

        api_version: Union[None, str]
        api_version = self.api_version

        api_path = self.api_path

        web_path = self.web_path


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "id": id,
            "name": name,
            "kind": kind,
            "params": params,
            "saved_at": saved_at,
            "api_version": api_version,
            "api_path": api_path,
            "web_path": web_path,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.saved_search_params import SavedSearchParams
        d = dict(src_dict)
        id = d.pop("id")

        name = d.pop("name")

        kind = d.pop("kind")

        params = SavedSearchParams.from_dict(d.pop("params"))




        saved_at = isoparse(d.pop("saved_at"))




        def _parse_api_version(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        api_version = _parse_api_version(d.pop("api_version"))


        api_path = d.pop("api_path")

        web_path = d.pop("web_path")

        saved_search = cls(
            id=id,
            name=name,
            kind=kind,
            params=params,
            saved_at=saved_at,
            api_version=api_version,
            api_path=api_path,
            web_path=web_path,
        )


        saved_search.additional_properties = d
        return saved_search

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
